/* ============================================================
   Catering Guys Connect — main.js
   ============================================================ */

'use strict';

/* ---- 1. Navbar scroll behaviour --------------------------- */
(function () {
    const nav = document.getElementById('mainNav');
    if (!nav) return;

    function onScroll() {
        if (window.scrollY > 50) {
            nav.classList.add('scrolled');
        } else {
            nav.classList.remove('scrolled');
        }
    }

    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll(); // run once on load
})();

/* ---- 2. Smooth scroll for anchor links -------------------- */
document.querySelectorAll('a[href^="#"]').forEach(function (anchor) {
    anchor.addEventListener('click', function (e) {
        const target = document.querySelector(this.getAttribute('href'));
        if (!target) return;
        e.preventDefault();
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
});

/* ---- 3. Mobile navbar auto-close on link click ------------ */
(function () {
    const toggler    = document.querySelector('.navbar-toggler');
    const navCollapse = document.getElementById('navbarNav');
    if (!navCollapse) return;

    navCollapse.querySelectorAll('.nav-link').forEach(function (link) {
        link.addEventListener('click', function () {
            if (navCollapse.classList.contains('show')) {
                toggler && toggler.click();
            }
        });
    });
})();

/* ---- 4. Counter animation (Intersection Observer) --------- */
function animateCounter(el) {
    const target   = parseInt(el.getAttribute('data-target') || el.textContent, 10);
    const duration = 1800; // ms
    const start    = performance.now();

    function update(now) {
        const elapsed = now - start;
        const progress = Math.min(elapsed / duration, 1);
        // ease-out cubic
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = Math.floor(eased * target);
        if (progress < 1) {
            requestAnimationFrame(update);
        } else {
            el.textContent = target;
        }
    }
    requestAnimationFrame(update);
}

(function () {
    const counters = document.querySelectorAll('.counter[data-target]');
    if (!counters.length) return;

    const obs = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (entry.isIntersecting) {
                animateCounter(entry.target);
                obs.unobserve(entry.target);
            }
        });
    }, { threshold: 0.4 });

    counters.forEach(function (c) { obs.observe(c); });
})();

/* ---- 5. Scroll reveal animations -------------------------- */
(function () {
    const reveals = document.querySelectorAll('.reveal');
    if (!reveals.length) return;

    const obs = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (entry.isIntersecting) {
                entry.target.classList.add('visible');
                obs.unobserve(entry.target);
            }
        });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });

    reveals.forEach(function (el) { obs.observe(el); });
})();

/* ---- 6. Contact form AJAX submission with toast ----------- */
(function () {
    const form  = document.getElementById('contactForm');
    const toast = document.getElementById('contactToast');
    if (!form) return;

    form.addEventListener('submit', function (e) {
        e.preventDefault();

        const name    = document.getElementById('contactName');
        const email   = document.getElementById('contactEmail');
        const message = document.getElementById('contactMessage');

        // Basic validation
        let valid = true;
        [name, email, message].forEach(function (field) {
            if (!field || !field.value.trim()) {
                field && field.classList.add('is-invalid');
                valid = false;
            } else {
                field && field.classList.remove('is-invalid');
            }
        });

        if (!valid) return;

        const btn = form.querySelector('[type="submit"]');
        const origText = btn.innerHTML;
        btn.innerHTML  = '<i class="fas fa-spinner fa-spin me-2"></i>Sending...';
        btn.disabled   = true;

        // Simulate async send (replace with real fetch to backend endpoint)
        setTimeout(function () {
            btn.innerHTML = origText;
            btn.disabled  = false;
            form.reset();

            // Show Bootstrap toast
            if (toast && window.bootstrap) {
                const bsToast = new window.bootstrap.Toast(toast, { delay: 4000 });
                bsToast.show();
            }
        }, 1200);
    });

    // Remove invalid class on input
    form.querySelectorAll('.form-control').forEach(function (input) {
        input.addEventListener('input', function () {
            this.classList.remove('is-invalid');
        });
    });
})();

/* ---- 7. Navbar active link highlighting on scroll --------- */
(function () {
    const sections = document.querySelectorAll('section[id]');
    const navLinks = document.querySelectorAll('#mainNav .nav-link');
    if (!sections.length || !navLinks.length) return;

    function setActive() {
        const scrollY = window.scrollY;
        let currentId = '';

        sections.forEach(function (section) {
            const top = section.offsetTop - 120;
            if (scrollY >= top) {
                currentId = section.id;
            }
        });

        navLinks.forEach(function (link) {
            link.classList.remove('active');
            const href = link.getAttribute('href');
            if (href === '#' + currentId) {
                link.classList.add('active');
            }
        });
    }

    window.addEventListener('scroll', setActive, { passive: true });
    setActive();
})();
