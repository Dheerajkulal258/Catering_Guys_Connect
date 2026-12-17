"""
AI-Based Worker Matching & Recommendation Service for Catering Guys Connect.

Uses Scikit-learn TF-IDF cosine similarity for skill/role matching combined with
weighted multi-criteria scoring (experience, availability, location/distance,
work history reliability, and worker ratings) to rank eligible workers and
generate human-readable explanations for each recommendation.
"""
import logging
import re
from datetime import datetime

from bson import ObjectId
from geopy.distance import geodesic
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.extensions import mongo

logger = logging.getLogger(__name__)


# Weights summing to 100 points
WEIGHTS = {
    'skills': 35.0,
    'experience': 20.0,
    'location': 15.0,
    'availability': 15.0,
    'history': 10.0,
    'rating': 5.0,
}


def _to_oid(value):
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(value)
    except Exception:
        return value


def _parse_years(exp_val):
    """Extract numeric years of experience from strings like '2 years' or '1-2 years'."""
    if isinstance(exp_val, (int, float)):
        return float(exp_val)
    text = str(exp_val or '').strip().lower()
    if not text or 'fresher' in text:
        return 0.0
    nums = [float(n) for n in re.findall(r'\d+(?:\.\d+)?', text)]
    if not nums:
        return 0.0
    # For ranges like "3-5 years", take the average
    return sum(nums) / len(nums)


def _times_overlap(start1, end1, start2, end2):
    """Return True if two HH:MM time windows overlap (or if times are missing)."""
    if not start1 or not end1 or not start2 or not end2:
        return True
    return start1 < end2 and start2 < end1


def has_overlapping_booking(worker_id, target_event):
    """Check if worker already has a confirmed booking overlapping target_event."""
    target_date = target_event.get('date')
    if not target_date:
        return False

    confirmed = list(mongo.db.bookings.find({
        'worker_id': worker_id,
        'status': 'confirmed',
        'event_id': {'$ne': target_event['_id']},
    }))
    for b in confirmed:
        other = mongo.db.events.find_one({'_id': b['event_id']})
        if not other or other.get('status') in ('cancelled', 'completed'):
            continue
        if str(other.get('date', '')) == str(target_date):
            if _times_overlap(
                target_event.get('start_time', ''),
                target_event.get('end_time', ''),
                other.get('start_time', ''),
                other.get('end_time', ''),
            ):
                return True
    return False


def _compute_tfidf_skill_similarities(event, workers):
    """
    Use Scikit-learn TfidfVectorizer + cosine_similarity to compare the event's
    skill & service requirements against each worker's skill & experience profile.
    Returns a list of floats in [0.0, 1.0] aligned with `workers`.
    """
    if not workers:
        return []

    req_skills = ' '.join(event.get('required_skills') or [])
    service_type = str(event.get('service_type') or '')
    event_query = f"{req_skills} {service_type}".strip().lower()
    if not event_query:
        return [0.5] * len(workers)

    worker_docs = []
    for w in workers:
        skills_text = ' '.join(w.get('skills') or [])
        exp_text = str(w.get('experience') or '')
        worker_docs.append(f"{skills_text} {exp_text}".strip().lower() or 'general catering')

    try:
        vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words='english')
        matrix = vectorizer.fit_transform([event_query] + worker_docs)
        sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
        return [float(max(0.0, min(1.0, s))) for s in sims]
    except Exception as exc:
        logger.debug('TF-IDF similarity fallback: %s', exc)
        return [0.0] * len(workers)


def _get_worker_rating_info(worker):
    """Fetch average rating from `worker_ratings` collection, or fall back to worker.rating."""
    try:
        ratings = list(mongo.db.worker_ratings.find({'worker_id': worker['_id']}))
        if ratings:
            vals = [float(r.get('rating', 0)) for r in ratings if r.get('rating') is not None]
            if vals:
                return round(sum(vals) / len(vals), 2), len(vals)
    except Exception:
        pass
    fallback = float(worker.get('rating', 0) or 0)
    return (round(fallback, 2), 1) if fallback > 0 else (0.0, 0)


def _get_worker_reliability(worker):
    """Compute completed events count and attendance reliability ratio from MongoDB."""
    try:
        completed = mongo.db.bookings.count_documents({
            'worker_id': worker['_id'],
            'status': 'completed',
        })
        withdrawn = mongo.db.bookings.count_documents({
            'worker_id': worker['_id'],
            'status': 'withdrawn',
        })
        total_events = max(int(worker.get('total_events', 0) or 0), completed)
        total_committed = completed + withdrawn
        completion_rate = (completed / total_committed) if total_committed > 0 else 1.0
        return total_events, round(completion_rate, 2)
    except Exception:
        return int(worker.get('total_events', 0) or 0), 1.0


def _score_location(worker, event):
    """
    Score location compatibility (0.0 to 1.0) and optional distance in km.
    Uses geopy geodesic distance if coordinates exist, otherwise city/area matching.
    """
    ev_lat = event.get('latitude')
    ev_lng = event.get('longitude')
    w_lat = worker.get('latitude')
    w_lng = worker.get('longitude')
    max_radius = float(event.get('max_selection_radius', 25) or 25)

    if ev_lat is not None and ev_lng is not None and w_lat is not None and w_lng is not None:
        try:
            dist_km = round(geodesic((float(ev_lat), float(ev_lng)), (float(w_lat), float(w_lng))).km, 1)
            if dist_km <= max_radius:
                ratio = max(0.2, 1.0 - (dist_km / max(max_radius, 1.0)) * 0.8)
                return ratio, f"{dist_km} km from venue (within {int(max_radius)} km radius)"
            return 0.1, f"{dist_km} km away (outside {int(max_radius)} km radius)"
        except Exception:
            pass

    target_loc = (event.get('preferred_worker_location') or event.get('location') or '').strip().lower()
    ev_city = (event.get('location') or '').strip().lower()
    w_city = (worker.get('city') or '').strip().lower()
    w_pref = (worker.get('preferred_location') or '').strip().lower()

    if not target_loc and not ev_city:
        return 0.6, 'No location restriction on event'

    if w_city and (w_city in target_loc or target_loc in w_city or w_city in ev_city or ev_city in w_city):
        return 1.0, f"Based in {worker.get('city')} (matches event location)"
    if w_pref and (w_pref in target_loc or target_loc in w_pref or w_pref in ev_city or ev_city in w_pref):
        return 0.85, f"Prefers working in {worker.get('preferred_location')}"
    if w_city or w_pref:
        return 0.25, f"Located in {worker.get('city') or worker.get('preferred_location')} (different area)"
    return 0.3, 'Worker city not specified'


def score_worker_for_event(worker, event, tfidf_sim=0.0):
    """
    Evaluate a single eligible worker against a catering event.
    Returns a recommendation dict containing match_score (0-100),
    score_breakdown, matched_skills, missing_skills, and human-readable reasons.
    """
    reasons = []

    # 1. Skills matching (exact overlap + TF-IDF semantic similarity)
    req_skills_raw = [s.strip() for s in (event.get('required_skills') or []) if s.strip()]
    req_skills_lower = {s.lower(): s for s in req_skills_raw}
    w_skills_raw = [s.strip() for s in (worker.get('skills') or []) if s.strip()]
    w_skills_lower = {s.lower() for s in w_skills_raw}

    matched_skills = [orig for low, orig in req_skills_lower.items() if low in w_skills_lower]
    missing_skills = [orig for low, orig in req_skills_lower.items() if low not in w_skills_lower]

    if req_skills_lower:
        exact_ratio = len(matched_skills) / len(req_skills_lower)
        skill_ratio = 0.7 * exact_ratio + 0.3 * tfidf_sim
        if matched_skills:
            reasons.append(
                f"Matches {len(matched_skills)}/{len(req_skills_lower)} required skills ({', '.join(matched_skills)})"
            )
        elif tfidf_sim >= 0.2:
            reasons.append(f"Related catering skills ({', '.join(w_skills_raw[:3])})")
        else:
            reasons.append("No direct overlap with required skills")
    else:
        skill_ratio = max(0.6, tfidf_sim)
        if w_skills_raw:
            reasons.append(f"Has skills: {', '.join(w_skills_raw[:3])}")

    skills_pts = round(WEIGHTS['skills'] * min(1.0, skill_ratio), 1)

    # 2. Experience matching
    min_exp = float(event.get('min_experience', 0) or 0)
    w_exp_yrs = _parse_years(worker.get('experience'))
    if min_exp <= 0:
        exp_ratio = min(1.0, 0.5 + (w_exp_yrs / 10.0) * 0.5)
        if w_exp_yrs > 0:
            reasons.append(f"{worker.get('experience')} of catering experience")
    elif w_exp_yrs >= min_exp:
        exp_ratio = min(1.0, 0.75 + min(w_exp_yrs - min_exp, 5.0) * 0.05)
        reasons.append(f"Meets experience requirement ({w_exp_yrs:g} yrs >= {min_exp:g} yrs)")
    else:
        exp_ratio = max(0.1, (w_exp_yrs / max(min_exp, 1.0)) * 0.6)
        reasons.append(f"Experience ({w_exp_yrs:g} yrs) is below {min_exp:g} yrs target")
    exp_pts = round(WEIGHTS['experience'] * exp_ratio, 1)

    # 3. Location / Distance
    loc_ratio, loc_reason = _score_location(worker, event)
    loc_pts = round(WEIGHTS['location'] * loc_ratio, 1)
    reasons.append(loc_reason)

    # 4. Availability
    avail = worker.get('availability', 'unavailable')
    if avail == 'available':
        avail_ratio = 1.0
        reasons.append('Currently available & schedule is conflict-free')
    elif avail == 'on_leave':
        avail_ratio = 0.2
        reasons.append('Currently marked On Leave')
    else:
        avail_ratio = 0.0
        reasons.append('Currently marked Unavailable')
    avail_pts = round(WEIGHTS['availability'] * avail_ratio, 1)

    # 5. Work history & reliability
    total_events, completion_rate = _get_worker_reliability(worker)
    history_ratio = min(1.0, (min(total_events, 15) / 15.0) * 0.6 + completion_rate * 0.4)
    if total_events > 0:
        reasons.append(f"Completed {total_events} event(s) ({int(completion_rate * 100)}% reliability)")
    else:
        reasons.append('New worker — ready for first assignment')
    history_pts = round(WEIGHTS['history'] * history_ratio, 1)

    # 6. Worker ratings (neutral 60% if unrated so new workers still get fair chances)
    avg_rating, rating_count = _get_worker_rating_info(worker)
    if rating_count > 0 and avg_rating > 0:
        rating_ratio = min(1.0, avg_rating / 5.0)
        reasons.append(f"Rated {avg_rating}/5 ({rating_count} review{'s' if rating_count != 1 else ''})")
    else:
        rating_ratio = 0.6
    rating_pts = round(WEIGHTS['rating'] * rating_ratio, 1)

    total_score = round(skills_pts + exp_pts + loc_pts + avail_pts + history_pts + rating_pts, 1)

    return {
        'worker': worker,
        'worker_id_str': str(worker['_id']),
        'match_score': min(100.0, max(0.0, total_score)),
        'matched_skills': matched_skills,
        'missing_skills': missing_skills,
        'experience_years': round(w_exp_yrs, 1),
        'total_events': total_events,
        'avg_rating': avg_rating,
        'rating_count': rating_count,
        'reasons': reasons,
        'score_breakdown': {
            'skills': skills_pts,
            'experience': exp_pts,
            'location': loc_pts,
            'availability': avail_pts,
            'history': history_pts,
            'rating': rating_pts,
        },
    }


def recommend_workers_for_event(event_or_id, exclude_worker_ids=None, limit=None,
                                include_unavailable=False, log_activity=False):
    """
    Analyze registered active workers and return a ranked list of AI recommendations
    (descending by match_score) for the given event.
    """
    if isinstance(event_or_id, dict):
        event = event_or_id
    else:
        event = mongo.db.events.find_one({'_id': _to_oid(event_or_id)})

    if not event:
        return []

    excluded = set(exclude_worker_ids or [])
    existing_bookings = list(mongo.db.bookings.find({'event_id': event['_id']}))
    for b in existing_bookings:
        excluded.add(b['worker_id'])

    query = {
        'status': 'active',
        '_id': {'$nin': list(excluded)},
    }
    if not include_unavailable:
        query['availability'] = 'available'

    candidates = list(mongo.db.workers.find(query))
    # Filter out workers with overlapping confirmed events on the same date/time
    eligible = [w for w in candidates if not has_overlapping_booking(w['_id'], event)]
    if not eligible:
        return []

    tfidf_sims = _compute_tfidf_skill_similarities(event, eligible)
    recommendations = [
        score_worker_for_event(worker, event, tfidf_sim=sim)
        for worker, sim in zip(eligible, tfidf_sims)
    ]
    recommendations.sort(key=lambda r: r['match_score'], reverse=True)

    if limit is not None:
        recommendations = recommendations[:limit]

    if log_activity and recommendations:
        try:
            mongo.db.ai_recommendations.insert_one({
                'event_id': event['_id'],
                'event_name': event.get('name', ''),
                'candidate_count': len(recommendations),
                'top_score': recommendations[0]['match_score'],
                'top_worker_ids': [r['worker']['_id'] for r in recommendations[:5]],
                'generated_at': datetime.utcnow(),
            })
        except Exception as exc:
            logger.warning('Could not log AI recommendation activity: %s', exc)

    return recommendations


def get_ai_matching_stats():
    """Return summary counts of AI worker recommendations generated for dashboards."""
    try:
        total_runs = mongo.db.ai_recommendations.count_documents({})
        latest = list(mongo.db.ai_recommendations.find().sort('generated_at', -1).limit(10))
        avg_top = round(
            sum(float(x.get('top_score', 0)) for x in latest) / len(latest), 1
        ) if latest else 0.0
        return {'total_recommendations_generated': total_runs, 'avg_top_match_score': avg_top}
    except Exception:
        return {'total_recommendations_generated': 0, 'avg_top_match_score': 0.0}
