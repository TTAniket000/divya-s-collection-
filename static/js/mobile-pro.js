/**
 * Divya's Collection — Mobile Professional Interactions
 * Touch gestures, swipe gallery, bottom nav active states, smooth animations
 */
(function() {
  'use strict';

  // ============================================================
  // 0. CSRF TOKEN HANDLING - Ensure all forms/POSTs include token
  // ============================================================
  function initCSRF() {
    // Read token from meta tag
    const meta = document.querySelector('meta[name="csrf-token"]');
    const token = meta?.content;

    if (!token) return;

    // Add to all forms
    document.querySelectorAll('form').forEach(form => {
      if (form.method.toLowerCase() === 'post' && !form.querySelector('input[name="csrf_token"]')) {
        const input = document.createElement('input');
        input.type = 'hidden';
        input.name = 'csrf_token';
        input.value = token;
        form.appendChild(input);
      }
    });

    // Add to fetch/XHR requests
    const originalFetch = window.fetch;
    window.fetch = function(url, options = {}) {
      if (['POST', 'PUT', 'PATCH', 'DELETE'].includes((options.method || 'GET').toUpperCase())) {
        options.headers = options.headers || {};
        if (typeof options.headers === 'object' && !Array.isArray(options.headers)) {
          options.headers['X-CSRF-Token'] = token;
        }
      }
      return originalFetch.call(this, url, options);
    };
  }

  // ============================================================
  // 1. MOBILE BOTTOM NAV - Active state based on current page
  // ============================================================
  function setActiveNav() {
    const path = window.location.pathname;
    const navItems = document.querySelectorAll('.mobile-bottom-nav .nav-item');

    navItems.forEach(item => {
      item.classList.remove('active');
      const href = item.getAttribute('href');
      if (href === '/' && (path === '/' || path === '')) {
        item.classList.add('active');
      } else if (href !== '/' && path.startsWith(href)) {
        item.classList.add('active');
      }
    });
  }

  // ============================================================
  // 2. SWIPE GALLERY - Touch-friendly product image carousel
  // ============================================================
  function initSwipeGallery() {
    const galleries = document.querySelectorAll('.swipe-gallery');

    galleries.forEach(gallery => {
      const slides = gallery.querySelectorAll('.swipe-slide');
      const indicatorsContainer = gallery.parentElement?.querySelector('.swipe-indicators');

      if (slides.length <= 1) return;

      // Create indicators if they don't exist
      if (!indicatorsContainer) {
        const newIndicators = document.createElement('div');
        newIndicators.className = 'swipe-indicators';
        gallery.after(newIndicators);
        slides.forEach((_, i) => {
          const dot = document.createElement('button');
          dot.className = 'swipe-dot' + (i === 0 ? ' active' : '');
          dot.setAttribute('aria-label', `Go to image ${i + 1}`);
          dot.addEventListener('click', () => {
            slides[i].scrollIntoView({ behavior: 'smooth', inline: 'center' });
          });
          newIndicators.appendChild(dot);
        });
      }

      // Update active indicator on scroll
      let scrollTimeout;
      gallery.addEventListener('scroll', () => {
        clearTimeout(scrollTimeout);
        scrollTimeout = setTimeout(() => {
          const centerX = gallery.scrollLeft + gallery.clientWidth / 2;
          slides.forEach((slide, i) => {
            const slideCenter = slide.offsetLeft + slide.clientWidth / 2;
            const dots = gallery.parentElement?.querySelectorAll('.swipe-dot');
            if (dots[i]) {
              dots[i].classList.toggle('active', Math.abs(slideCenter - centerX) < slide.clientWidth / 2);
            }
          });
        }, 50);
      }, { passive: true });
    });
  }

  // ============================================================
  // 3. STAGGERED ENTRY ANIMATIONS - IntersectionObserver
  // ============================================================
  function initStaggeredAnimations() {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add('stagger-in');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.1, rootMargin: '0px 0px -50px 0px' });

    document.querySelectorAll('.pro-grid, .trust-strip, .section-head, .hero-slider').forEach(el => {
      observer.observe(el);
    });
  }

  // ============================================================
  // 4. SMOOTH THEME TRANSITION - Prevent flash on theme change
  // ============================================================
  function initThemeTransition() {
    const toggle = document.querySelector('[data-action="toggle-theme"]');
    if (!toggle) return;

    toggle.addEventListener('click', () => {
      document.documentElement.style.transition =
        'background-color 0.4s cubic-bezier(0.4, 0, 0.2, 1), color 0.4s cubic-bezier(0.4, 0, 0.2, 1)';
      setTimeout(() => {
        document.documentElement.style.transition = '';
      }, 500);
    });
  }

  // ============================================================
  // 5. TOUCH FEEDBACK - Visual feedback on touch
  // ============================================================
  function initTouchFeedback() {
    const touchElements = document.querySelectorAll('.touch-btn, .nav-item, .pro-wish, .pill, .mobile-pill');

    touchElements.forEach(el => {
      el.addEventListener('touchstart', () => {
        el.style.transform = 'scale(0.98)';
      }, { passive: true });

      el.addEventListener('touchend', () => {
        el.style.transform = '';
      }, { passive: true });

      el.addEventListener('touchcancel', () => {
        el.style.transform = '';
      }, { passive: true });
    });
  }

  // ============================================================
  // 6. CART/WISHLIST BADGE SYNC
  // ============================================================
  function updateBadges() {
    // This would sync with your existing cart/wishlist system
    const cartCount = document.querySelector('[data-cart-count]');
    const wishCount = document.querySelector('[data-wish-count]');

    // Example: read from localStorage or your existing system
    try {
      const cart = JSON.parse(localStorage.getItem('dc_cart') || '[]');
      const wish = JSON.parse(localStorage.getItem('dc_wish') || '[]');

      if (cartCount) {
        cartCount.textContent = cart.reduce((sum, item) => sum + (item.qty || 1), 0);
        cartCount.classList.toggle('badge-empty', cart.length === 0);
      }
      if (wishCount) {
        wishCount.textContent = wish.length;
        wishCount.classList.toggle('badge-empty', wish.length === 0);
      }
    } catch (e) {
      // Silently fail if localStorage not available
    }
  }

  // ============================================================
  // 7. LAZY LOADING IMAGES - Native with fallback
  // ============================================================
  function initLazyImages() {
    if ('loading' in HTMLImageElement.prototype) return; // Native supported

    const lazyImages = document.querySelectorAll('img[loading="lazy"]');
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          const img = entry.target;
          img.src = img.dataset.src || img.src;
          img.removeAttribute('loading');
          observer.unobserve(img);
        }
      });
    }, { rootMargin: '100px' });

    lazyImages.forEach(img => observer.observe(img));
  }

  // ============================================================
  // 8. SMOOTH SCROLL ANCHOR LINKS
  // ============================================================
  function initSmoothScroll() {
    document.querySelectorAll('a[href^="#"]').forEach(anchor => {
      anchor.addEventListener('click', function(e) {
        const targetId = this.getAttribute('href');
        if (targetId === '#') return;
        const target = document.querySelector(targetId);
        if (target) {
          e.preventDefault();
          target.scrollIntoView({ behavior: 'smooth', block: 'start' });
          history.pushState(null, '', targetId);
        }
      });
    });
  }

  // ============================================================
  // INITIALIZATION
  // ============================================================
  function init() {
    initCSRF();
    setActiveNav();
    initSwipeGallery();
    initStaggeredAnimations();
    initThemeTransition();
    initTouchFeedback();
    updateBadges();
    initLazyImages();
    initSmoothScroll();

    // Re-run badge updates when storage changes (cross-tab sync)
    window.addEventListener('storage', updateBadges);

    // Expose for manual trigger if needed
    window.DivyaCollection = {
      updateBadges,
      setActiveNav
    };
  }

  // Run when DOM is ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();