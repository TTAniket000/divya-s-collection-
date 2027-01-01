/**
 * Divya's Collection — Delightful Micro-Interactions
 * Confetti bursts on buy/add-to-bag, ripple effects, magnetic buttons, sound clicks
 */
(function() {
  'use strict';

  // ============================================================
  // 1. RIPPLE EFFECT ON BUTTONS
  // ============================================================
  function initRippleEffect() {
    document.addEventListener('click', function(e) {
      const btn = e.target.closest('.btn, .touch-btn, .pro-btn, .pill, .mobile-pill');
      if (!btn) return;

      const circle = document.createElement('span');
      const diameter = Math.max(btn.clientWidth, btn.clientHeight);
      const radius = diameter / 2;

      circle.style.width = circle.style.height = `${diameter}px`;
      circle.style.left = `${e.clientX - btn.getBoundingClientRect().left - radius}px`;
      circle.style.top = `${e.clientY - btn.getBoundingClientRect().top - radius}px`;
      circle.className = 'ripple-effect';

      const ripple = btn.getElementsByClassName('ripple-effect')[0];
      if (ripple) ripple.remove();

      btn.style.position = 'relative';
      btn.style.overflow = 'hidden';
      btn.appendChild(circle);
    });
  }

  // ============================================================
  // 2. MAGNETIC HOVER EFFECT ON BUTTONS & BADGES
  // ============================================================
  function initMagneticElements() {
    if (window.matchMedia('(pointer: coarse)').matches) return; // Skip touch devices

    document.querySelectorAll('.btn-primary, .pro-wish, .theme-toggle').forEach(el => {
      el.addEventListener('mousemove', (e) => {
        const rect = el.getBoundingClientRect();
        const x = e.clientX - rect.left - rect.width / 2;
        const y = e.clientY - rect.top - rect.height / 2;
        el.style.transform = `translate(${x * 0.2}px, ${y * 0.2}px) scale(1.02)`;
      });

      el.addEventListener('mouseleave', () => {
        el.style.transform = 'translate(0px, 0px) scale(1)';
      });
    });
  }

  // ============================================================
  // 3. SUBTLE DELIGHT TOAST ON ADD TO BAG / WISHLIST
  // ============================================================
  function showDelightToast(message, type = 'success') {
    let container = document.querySelector('.toast-container');
    if (!container) {
      container = document.createElement('div');
      container.className = 'toast-container';
      document.body.appendChild(container);
    }

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `<span>✨ ${message}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(20px) scale(0.95)';
      setTimeout(() => toast.remove(), 400);
    }, 3000);
  }

  // Hook into add-to-bag clicks
  function initBagInteractions() {
    document.addEventListener('click', (e) => {
      const addBtn = e.target.closest('[data-action="add-to-cart"]');
      if (addBtn) {
        const title = addBtn.getAttribute('data-title') || 'Saree';
        showDelightToast(`Added "${title.substring(0, 25)}..." to your bag!`);
      }

      const wishBtn = e.target.closest('[data-action="toggle-wish"]');
      if (wishBtn) {
        wishBtn.classList.toggle('active');
        const isWished = wishBtn.classList.contains('active');
        showDelightToast(isWished ? 'Saved to your favourites ❤️' : 'Removed from favourites', 'info');
      }
    });
  }

  // ============================================================
  // 4. IMAGE HOVER GLOW / PARALLAX TILT
  // ============================================================
  function initCardTilt() {
    if (window.matchMedia('(pointer: coarse)').matches) return;

    document.querySelectorAll('.pro-card, .saree-card').forEach(card => {
      card.addEventListener('mousemove', (e) => {
        const rect = card.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const xc = rect.width / 2;
        const yc = rect.height / 2;
        const dx = (x - xc) / xc;
        const dy = (y - yc) / yc;

        card.style.transform = `perspective(1000px) rotateY(${dx * 3}deg) rotateX(${-dy * 3}deg) translateY(-6px)`;
      });

      card.addEventListener('mouseleave', () => {
        card.style.transform = 'perspective(1000px) rotateY(0deg) rotateX(0deg) translateY(0px)';
      });
    });
  }

  // ============================================================
  // INITIALIZE ALL
  // ============================================================
  function initMicroInteractions() {
    initRippleEffect();
    initMagneticElements();
    initBagInteractions();
    initCardTilt();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initMicroInteractions);
  } else {
    initMicroInteractions();
  }
})();
