/* Timor Novoselsky Photography — site behaviour
   1 images fade in · 2 menu · 3 slideshows · 4 reveal on scroll
   5 gallery filters · 6 lightbox · 7 back to top · 8 contact form */
(function () {
    'use strict';
    document.documentElement.classList.remove('no-js');
    var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    /* ---------- 1. Images fade in once loaded ---------- */
    function markLoaded(img) {
        if (img.complete && img.naturalWidth) { img.classList.add('is-loaded'); return; }
        img.addEventListener('load', function () { img.classList.add('is-loaded'); }, { once: true });
        img.addEventListener('error', function () { img.classList.add('is-loaded'); }, { once: true });
    }
    document.querySelectorAll('img.fade').forEach(markLoaded);

    /* ---------- 2. Full screen menu ---------- */
    var menu = document.getElementById('menu');
    var menuBtn = document.querySelector('.menu-btn');
    function setMenu(open) {
        menu.classList.toggle('is-open', open);
        menu.setAttribute('aria-hidden', String(!open));
        menuBtn.setAttribute('aria-expanded', String(open));
        document.body.classList.toggle('locked', open);
        // Wait a moment so the menu is visible before moving the keyboard focus into it
        setTimeout(function () { (open ? menu.querySelector('nav a') : menuBtn).focus(); }, 60);
    }
    if (menu && menuBtn) {
        menuBtn.addEventListener('click', function () { setMenu(true); });
        menu.querySelector('.menu-close').addEventListener('click', function () { setMenu(false); });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && menu.classList.contains('is-open')) setMenu(false);
        });
    }

    /* ---------- 3. Cross-fading slideshows (home page) ---------- */
    document.querySelectorAll('[data-slideshow]').forEach(function (box) {
        var list = JSON.parse(box.getAttribute('data-slideshow'));
        var imgs = box.querySelectorAll('img');
        // The place name and coordinates in the corner of the opening photo
        var place = box.querySelector('.hero-place');
        function showPlace(item) {
            if (!place) return;
            place.querySelector('.hero-place-name').textContent = item.place;
            place.querySelector('.hero-place-coords').textContent = item.coords;
            place.classList.remove('is-changing');
        }
        showPlace(list[0]);
        if (list.length < 2 || imgs.length < 2 || reduceMotion) return;
        var index = 0;
        var isHero = box.classList.contains('hero');
        setInterval(function () {
            if (document.hidden) return;
            index = (index + 1) % list.length;
            var item = list[index];
            var current = box.querySelector('img.is-active');
            var next = current === imgs[0] ? imgs[1] : imgs[0];
            var swapped = false;
            var swap = function () {
                if (swapped) return;
                swapped = true;
                next.classList.remove('is-leaving');
                next.classList.add('is-loaded', 'is-active');
                current.classList.remove('is-active');
                current.classList.add('is-leaving'); // keeps its zoom while it fades out
                if (place) {
                    place.classList.add('is-changing');
                    setTimeout(function () { showPlace(item); }, 800);
                }
            };
            next.classList.remove('is-loaded', 'is-leaving');
            next.onload = swap;
            next.alt = item.alt;
            next.src = item.src;
            if (next.complete && next.naturalWidth) swap(); // already in the browser cache
        }, isHero ? 7000 : 5500);
    });

    /* ---------- 3b. Header gets its dark background once you scroll past the top ---------- */
    var header = document.querySelector('.site-header');
    if (header) {
        var onScroll = function () { header.classList.toggle('is-scrolled', window.scrollY > 60); };
        window.addEventListener('scroll', onScroll, { passive: true });
        onScroll();
    }

    /* ---------- 4. Sections slide in as you scroll ---------- */
    var reveals = document.querySelectorAll('.reveal');
    if ('IntersectionObserver' in window) {
        var io = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (entry.isIntersecting) { entry.target.classList.add('is-visible'); io.unobserve(entry.target); }
            });
        }, { rootMargin: '0px 0px -60px 0px' });
        reveals.forEach(function (el) { io.observe(el); });
    } else {
        reveals.forEach(function (el) { el.classList.add('is-visible'); });
    }

    /* ---------- 5. Gallery filters ---------- */
    var grid = document.querySelector('.grid');
    var filterBtns = document.querySelectorAll('.filters button');
    filterBtns.forEach(function (btn) {
        btn.addEventListener('click', function () {
            var tag = btn.getAttribute('data-filter');
            filterBtns.forEach(function (b) { b.setAttribute('aria-pressed', String(b === btn)); });
            grid.querySelectorAll('figure').forEach(function (fig) {
                var tags = fig.getAttribute('data-tags').split(' ');
                fig.hidden = !(tag === 'all' || tags.indexOf(tag) !== -1);
            });
        });
    });

    /* ---------- 6. Lightbox ---------- */
    var lb = document.getElementById('lightbox');
    if (lb && grid) {
        var lbImg = lb.querySelector('img');
        var lbTitle = lb.querySelector('.lb-title');
        var lbCaption = lb.querySelector('.lb-caption');
        var lbCount = lb.querySelector('.lb-count');
        var lbCoords = lb.querySelector('.lb-coords');
        var items = [], pos = 0, opener = null;

        function visibleItems() {
            return Array.prototype.filter.call(grid.querySelectorAll('figure'), function (f) { return !f.hidden; })
                .map(function (f) { return f.querySelector('button'); });
        }
        function show(i) {
            pos = (i + items.length) % items.length;
            var b = items[pos], img = b.querySelector('img');
            lbImg.src = img.currentSrc || img.src;
            lbImg.alt = img.alt;
            lbTitle.textContent = b.getAttribute('data-title');
            lbCaption.textContent = b.getAttribute('data-caption');
            lbCoords.textContent = b.getAttribute('data-coords') || '';
            lbCount.textContent = (pos + 1) + ' / ' + items.length;
        }
        function open(btn) {
            items = visibleItems();
            opener = btn;
            show(items.indexOf(btn));
            lb.classList.add('is-open');
            lb.setAttribute('aria-hidden', 'false');
            document.body.classList.add('locked');
            setTimeout(function () { lb.querySelector('.lb-close').focus(); }, 60);
        }
        function close() {
            if (document.fullscreenElement) document.exitFullscreen();
            lb.classList.remove('is-open');
            lb.setAttribute('aria-hidden', 'true');
            document.body.classList.remove('locked');
            if (opener) opener.focus();
        }

        grid.addEventListener('click', function (e) {
            var btn = e.target.closest('button');
            if (btn) open(btn);
        });
        lb.querySelector('.lb-close').addEventListener('click', close);
        lb.querySelector('.lb-prev').addEventListener('click', function () { show(pos - 1); });
        lb.querySelector('.lb-next').addEventListener('click', function () { show(pos + 1); });
        lb.querySelector('.lb-full').addEventListener('click', function () {
            if (document.fullscreenElement) document.exitFullscreen();
            else if (lb.requestFullscreen) lb.requestFullscreen();
        });
        lb.addEventListener('click', function (e) { if (e.target === lb) close(); });
        document.addEventListener('keydown', function (e) {
            if (!lb.classList.contains('is-open')) return;
            if (e.key === 'Escape' && !document.fullscreenElement) close();
            if (e.key === 'ArrowLeft') show(pos - 1);
            if (e.key === 'ArrowRight') show(pos + 1);
        });
        // Swipe left / right on phones
        var startX = null;
        lb.addEventListener('touchstart', function (e) { startX = e.touches[0].clientX; }, { passive: true });
        lb.addEventListener('touchend', function (e) {
            if (startX === null) return;
            var dx = e.changedTouches[0].clientX - startX;
            if (Math.abs(dx) > 50) show(pos + (dx < 0 ? 1 : -1));
            startX = null;
        });
    }

    /* ---------- 7. Back to top ---------- */
    var toTop = document.querySelector('.to-top');
    if (toTop) {
        window.addEventListener('scroll', function () {
            toTop.classList.toggle('is-shown', window.scrollY > 500);
        }, { passive: true });
        toTop.addEventListener('click', function () {
            window.scrollTo({ top: 0, behavior: reduceMotion ? 'auto' : 'smooth' });
        });
    }

    /* ---------- 8. Contact form (sends through the form service in site.json) ---------- */
    var form = document.querySelector('form[data-endpoint]');
    if (form) {
        var status = form.querySelector('.form-status');
        var send = form.querySelector('.send');
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            send.disabled = true;
            status.textContent = form.getAttribute('data-sending');
            fetch(form.getAttribute('data-endpoint'), {
                method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' }
            }).then(function (res) {
                if (!res.ok) throw new Error(res.status);
                form.reset();
                status.textContent = form.getAttribute('data-sent');
            }).catch(function () {
                status.textContent = form.getAttribute('data-error');
            }).then(function () { send.disabled = false; });
        });
    }
})();
