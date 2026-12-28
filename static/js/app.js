/* =========================================================================
   Divya's Collection — storefront JavaScript
   -------------------------------------------------------------------------
   Everything is wired with data-* attributes + event delegation, so no
   button depends on an inline onclick string with a product title inside it.
   Sections: storage, cart, favourites, drawers, theme, recently viewed,
   bag & checkout, product page, order tracking, admin AI entry, boot.
   ========================================================================= */
"use strict";

(function () {
  /* The hs_* keys are kept on purpose: customers who saved a bag or their
     favourites before the rename keep them. New features use dc_*. */
  const CART_KEY = "hs_cart";
  const WISH_KEY = "hs_wishlist";
  const COUPON_KEY = "hs_coupon";
  const THEME_KEY = "dc_theme";
  const RECENT_KEY = "dc_recent";
  const PIN_KEY = "dc_pincode";
  const PLACEHOLDER = "/static/img/placeholder.svg";

  /* ------------------------------------------------------------------ */
  /*  Storage helpers                                                    */
  /* ------------------------------------------------------------------ */
  function readJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      if (!raw) return fallback;
      const value = JSON.parse(raw);
      return value === null || value === undefined ? fallback : value;
    } catch (err) {
      console.warn("Could not read", key, err);
      return fallback;
    }
  }

  function writeJSON(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (err) {
      console.warn("Could not save", key, err);
    }
  }

  function money(n) {
    const num = Number(n) || 0;
    return "\u20B9" + num.toLocaleString("en-IN", { maximumFractionDigits: 0 });
  }

  function escapeHtml(str) {
    return String(str === null || str === undefined ? "" : str).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  /* ------------------------------------------------------------------ */
  /*  Theme (light / dark)                                               */
  /* ------------------------------------------------------------------ */
  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function paintTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.style.colorScheme = theme;
    const meta = document.getElementById("themeColorMeta");
    if (meta) meta.setAttribute("content", theme === "dark" ? "#14110F" : "#FAF8F4");
    document.querySelectorAll(".theme-toggle").forEach(function (button) {
      button.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
      button.title = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
    });
  }

  function setTheme(theme) {
    paintTheme(theme);
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch (err) {
      /* a blocked storage just means the choice lasts for this page */
    }
  }

  function toggleTheme() {
    const next = currentTheme() === "dark" ? "light" : "dark";

    // Add circular reveal animation if supported
    if (document.startViewTransition) {
      document.startViewTransition(() => {
        setTheme(next);
      });
    } else {
      setTheme(next);
    }

    toast(next === "dark" ? "Dark mode on" : "Light mode on");
  }

  /* ------------------------------------------------------------------ */
  /*  Recently viewed                                                    */
  /* ------------------------------------------------------------------ */
  function getRecent() {
    const list = readJSON(RECENT_KEY, []);
    return Array.isArray(list) ? list : [];
  }

  function recordProductView() {
    const body = document.body;
    const id = body && body.getAttribute("data-product-id");
    const card = document.querySelector(".pdp-grid");
    if (!id || !card) return;
    const titleEl = document.querySelector(".pdp-title");
    const priceEl = document.querySelector(".pdp-price");
    const imageEl = document.getElementById("activeGalleryImg");
    const metaEl = document.querySelector(".pdp-highlights");
    const entry = {
      id: id,
      title: titleEl ? titleEl.textContent.trim() : "Saree",
      price: priceEl ? priceEl.textContent.trim() : "",
      image: imageEl ? imageEl.getAttribute("src") : PLACEHOLDER,
      fabric: metaEl ? metaEl.textContent.replace(/\s+/g, " ").trim().slice(0, 60) : ""
    };
    const list = getRecent().filter(function (item) {
      return String(item.id) !== String(id);
    });
    list.unshift(entry);
    writeJSON(RECENT_KEY, list.slice(0, 8));
  }

  function renderRecentlyViewed() {
    const section = document.getElementById("recentlyViewedSection");
    const rail = document.getElementById("recentlyViewedRail");
    if (!section || !rail) return;
    const items = getRecent().filter(function (item) {
      return String(item.id) !== String(document.body.getAttribute("data-product-id") || "");
    });
    if (!items.length) {
      section.hidden = true;
      return;
    }
    rail.innerHTML = items.map(function (item) {
      return (
        '<a class="rail-card" href="/saree/' + encodeURIComponent(item.id) + '">' +
          '<span class="rail-thumb"><img src="' + escapeHtml(item.image) + '" alt="" loading="lazy"></span>' +
          '<span class="rail-title">' + escapeHtml(item.title) + "</span>" +
          '<span class="rail-price">' + escapeHtml(item.price) + "</span>" +
        "</a>"
      );
    }).join("");
    section.hidden = false;
  }

  function clearRecentlyViewed() {
    writeJSON(RECENT_KEY, []);
    renderRecentlyViewed();
    toast("Recently viewed cleared");
  }

  /* ------------------------------------------------------------------ */
  /*  Small motion helpers                                               */
  /* ------------------------------------------------------------------ */
  function prefersReducedMotion() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function initReveal() {
    const targets = document.querySelectorAll(".reveal");
    if (!targets.length) return;
    if (prefersReducedMotion() || !("IntersectionObserver" in window)) {
      targets.forEach(function (el) {
        el.classList.add("is-visible");
      });
      return;
    }
    const observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.06 });
    targets.forEach(function (el) {
      observer.observe(el);
    });
  }

  function initHero() {
    const track = document.getElementById("heroTrack");
    if (!track || track.children.length <= 1) return;
    const sliderEl = track.closest(".hero-slider");
    const dots = document.getElementById("heroDots");
    const slides = Array.prototype.slice.call(track.children);
    let index = 0;

    if (sliderEl && !sliderEl.querySelector(".hero-arrow-prev")) {
      const prevBtn = document.createElement("button");
      prevBtn.type = "button";
      prevBtn.className = "hero-arrow hero-arrow-prev";
      prevBtn.innerHTML = "&#10094;";
      prevBtn.setAttribute("aria-label", "Previous slide");
      prevBtn.addEventListener("click", function () {
        show((index - 1 + slides.length) % slides.length);
        restart();
      });

      const nextBtn = document.createElement("button");
      nextBtn.type = "button";
      nextBtn.className = "hero-arrow hero-arrow-next";
      nextBtn.innerHTML = "&#10095;";
      nextBtn.setAttribute("aria-label", "Next slide");
      nextBtn.addEventListener("click", function () {
        show((index + 1) % slides.length);
        restart();
      });

      sliderEl.appendChild(prevBtn);
      sliderEl.appendChild(nextBtn);
    }

    if (dots) {
      slides.forEach(function (_, position) {
        const dot = document.createElement("button");
        dot.type = "button";
        dot.setAttribute("aria-label", "Show slide " + (position + 1));
        dot.addEventListener("click", function () {
          show(position);
          restart();
        });
        dots.appendChild(dot);
      });
    }

    function show(position) {
      index = position;
      track.style.transform = "translateX(-" + index * 100 + "%)";
      if (dots) {
        Array.prototype.forEach.call(dots.children, function (dot, position2) {
          dot.classList.toggle("is-active", position2 === index);
        });
      }
    }

    let timer = null;
    function restart() {
      if (timer) window.clearInterval(timer);
      if (prefersReducedMotion()) return;
      timer = window.setInterval(function () {
        show((index + 1) % slides.length);
      }, 5200);
    }

    show(0);
    restart();
    track.addEventListener("mouseenter", function () {
      if (timer) window.clearInterval(timer);
      timer = null;
    });
    track.addEventListener("mouseleave", restart);
  }

  function initStickyHeader() {
    const header = document.querySelector(".site-header");
    if (!header) return;
    function onScroll() {
      header.classList.toggle("is-scrolled", window.scrollY > 6);
    }
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  /* ------------------------------------------------------------------ */
  /*  Cart                                                               */
  /* ------------------------------------------------------------------ */
  function getCart() {
    const cart = readJSON(CART_KEY, []);
    return Array.isArray(cart) ? cart : [];
  }

  function saveCart(cart) {
    writeJSON(CART_KEY, cart);
    updateBadges();
    renderCart();
    renderBagPage();
  }

  function addToCart(item, options) {
    const opts = options || {};
    const cart = getCart();
    const id = String(item.id);
    const color = item.color || "Default";
    const found = cart.find(function (row) {
      return String(row.id) === id && (row.color || "Default") === color;
    });

    if (found) {
      found.qty = Math.min(10, (Number(found.qty) || 1) + (Number(item.qty) || 1));
    } else {
      cart.push({
        id: item.id,
        title: item.title,
        price: Number(item.price) || 0,
        image: item.image || PLACEHOLDER,
        color: color,
        qty: Math.max(1, Number(item.qty) || 1)
      });
    }

    saveCart(cart);
    toast("Added to your bag \u2014 " + color, "success");

    if (opts.redirect) {
      window.location.href = "/bag";
      return;
    }
    if (opts.openDrawer) openModal("cartDrawer");
  }

  function cartCount() {
    return getCart().reduce(function (sum, row) {
      return sum + (Number(row.qty) || 0);
    }, 0);
  }

  function cartSubtotal() {
    return getCart().reduce(function (sum, row) {
      return sum + (Number(row.price) || 0) * (Number(row.qty) || 0);
    }, 0);
  }

  function currentCoupon() {
    const coupon = readJSON(COUPON_KEY, null);
    if (!coupon || !coupon.code) return null;
    return coupon;
  }

  function couponDiscount() {
    const coupon = currentCoupon();
    if (!coupon) return 0;
    return Math.min(Number(coupon.discount) || 0, cartSubtotal());
  }

  /* ------------------------------------------------------------------ */
  /*  Wishlist                                                           */
  /* ------------------------------------------------------------------ */
  function getWishlist() {
    const list = readJSON(WISH_KEY, []);
    return Array.isArray(list) ? list : [];
  }

  function isWished(id) {
    return getWishlist().some(function (row) {
      return String(row.id) === String(id);
    });
  }

  function toggleWish(payload) {
    let list = getWishlist();
    const id = String(payload.id);
    const exists = list.some(function (row) {
      return String(row.id) === id;
    });

    if (exists) {
      list = list.filter(function (row) {
        return String(row.id) !== id;
      });
      toast("Removed from favourites");
    } else {
      list.push({
        id: payload.id,
        title: payload.title,
        price: Number(payload.price) || 0,
        image: payload.image || PLACEHOLDER
      });
      toast("Saved to favourites \u2665", "success");
    }

    writeJSON(WISH_KEY, list);
    updateBadges();
    renderWishlist();
    syncWishButtons();
  }

  function syncWishButtons() {
    document.querySelectorAll("[data-wish-id]").forEach(function (btn) {
      const on = isWished(btn.getAttribute("data-wish-id"));
      btn.textContent = on ? "\u2665" : "\u2661";
      btn.classList.toggle("is-wished", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      if (btn.hasAttribute("data-wish-label")) {
        btn.setAttribute("data-wish-label", on ? "In favourites" : "Add to favourites");
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /*  Badges / drawers / toast                                           */
  /* ------------------------------------------------------------------ */
  function updateBadges() {
    const count = cartCount();
    document.querySelectorAll("[data-cart-count]").forEach(function (el) {
      el.textContent = count;
      el.classList.toggle("badge-empty", count === 0);
    });
    const wished = getWishlist().length;
    document.querySelectorAll("[data-wish-count]").forEach(function (el) {
      el.textContent = wished;
      el.classList.toggle("badge-empty", wished === 0);
    });
  }

  function openModal(id) {
    const el = document.getElementById(id);
    if (!el) {
      console.warn("No drawer called", id);
      return;
    }
    el.classList.add("open");
    document.body.classList.add("drawer-open");
    if (id === "cartDrawer") renderCart();
    if (id === "wishlistDrawer") renderWishlist();
    if (id === "accountDrawer" && typeof loadCustomerSession === "function") loadCustomerSession();
  }

  function closeModal(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.remove("open");
    if (!document.querySelector(".drawer-backdrop.open")) {
      document.body.classList.remove("drawer-open");
    }
  }

  function closeAllModals() {
    document.querySelectorAll(".drawer-backdrop.open").forEach(function (el) {
      el.classList.remove("open");
    });
    document.body.classList.remove("drawer-open");
  }

  function toast(message, kind) {
    let host = document.getElementById("toastHost");
    if (!host) {
      host = document.createElement("div");
      host.id = "toastHost";
      host.className = "toast-host";
      document.body.appendChild(host);
    }
    const el = document.createElement("div");
    el.className = "toast" + (kind ? " toast-" + kind : "");
    el.textContent = message;
    host.appendChild(el);
    window.setTimeout(function () {
      el.classList.add("toast-out");
      window.setTimeout(function () {
        el.remove();
      }, 260);
    }, 2600);
  }

  /* ------------------------------------------------------------------ */
  /*  Cart rendering (drawer + /bag page)                                */
  /* ------------------------------------------------------------------ */
  function cartRowHtml(row, compact) {
    const image = row.image || PLACEHOLDER;
    const qty = Number(row.qty) || 1;
    return (
      '<div class="bag-line" data-line-id="' + escapeHtml(row.id) + '" data-line-color="' + escapeHtml(row.color) + '">' +
        '<img src="' + escapeHtml(image) + '" alt="' + escapeHtml(row.title) + '" onerror="this.src=\'' + PLACEHOLDER + '\'">' +
        '<div class="bag-line-body">' +
          '<a class="bag-line-title" href="/saree/' + escapeHtml(row.id) + '">' + escapeHtml(row.title) + "</a>" +
          '<div class="bag-line-meta">Colour: <strong>' + escapeHtml(row.color) + "</strong></div>" +
          '<div class="bag-line-price">' + money(row.price) + " \u00d7 " + qty + " = <strong>" + money(row.price * qty) + "</strong></div>" +
          '<div class="qty-row">' +
            '<button type="button" class="qty-btn" data-action="qty-down" data-id="' + escapeHtml(row.id) + '" data-color="' + escapeHtml(row.color) + '" aria-label="Decrease quantity">\u2212</button>' +
            '<span class="qty-value">' + qty + "</span>" +
            '<button type="button" class="qty-btn" data-action="qty-up" data-id="' + escapeHtml(row.id) + '" data-color="' + escapeHtml(row.color) + '" aria-label="Increase quantity">+</button>' +
            (compact ? "" : '<button type="button" class="link-danger" data-action="remove-line" data-id="' + escapeHtml(row.id) + '" data-color="' + escapeHtml(row.color) + '">Remove</button>') +
          "</div>" +
        "</div>" +
        (compact ? '<button type="button" class="link-danger" data-action="remove-line" data-id="' + escapeHtml(row.id) + '" data-color="' + escapeHtml(row.color) + '" aria-label="Remove">&times;</button>' : "") +
      "</div>"
    );
  }

  function renderCart() {
    const list = document.getElementById("cartItemsList");
    if (!list) return;
    const cart = getCart();
    if (!cart.length) {
      list.innerHTML =
        '<div class="empty-state"><p>Your bag is empty.</p><a class="btn btn-primary" href="/" data-action="close-all">Browse sarees</a></div>';
    } else {
      list.innerHTML = cart.map(function (row) {
        return cartRowHtml(row, true);
      }).join("");
    }
    const subtotal = cartSubtotal();
    const discount = couponDiscount();
    setText("cartSubtotal", money(subtotal));
    setText("cartDiscount", "-" + money(discount));
    setText("cartTotal", money(Math.max(0, subtotal - discount)));
    const couponNote = document.getElementById("cartCouponNote");
    if (couponNote) {
      const coupon = currentCoupon();
      couponNote.textContent = coupon ? "Coupon " + coupon.code + " applied" : "";
    }
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  }

  function renderWishlist() {
    const list = document.getElementById("wishlistItemsList");
    if (!list) return;
    const wishlist = getWishlist();
    if (!wishlist.length) {
      list.innerHTML = '<div class="empty-state"><p>No favourites yet. Tap \u2661 on any saree.</p></div>';
      return;
    }
    list.innerHTML = wishlist.map(function (row) {
      return (
        '<div class="bag-line">' +
          '<img src="' + escapeHtml(row.image || PLACEHOLDER) + '" alt="' + escapeHtml(row.title) + '" onerror="this.src=\'' + PLACEHOLDER + '\'">' +
          '<div class="bag-line-body">' +
            '<a class="bag-line-title" href="/saree/' + escapeHtml(row.id) + '">' + escapeHtml(row.title) + "</a>" +
            '<div class="bag-line-price">' + money(row.price) + "</div>" +
            '<div class="qty-row">' +
              '<button type="button" class="btn btn-primary btn-small" data-action="move-to-bag" data-id="' + escapeHtml(row.id) + '">Move to Bag</button>' +
              '<button type="button" class="link-danger" data-action="remove-wish" data-id="' + escapeHtml(row.id) + '">Remove</button>' +
            "</div>" +
          "</div>" +
        "</div>"
      );
    }).join("");
  }

  function changeQty(id, color, delta) {
    const cart = getCart();
    const row = cart.find(function (item) {
      return String(item.id) === String(id) && String(item.color) === String(color);
    });
    if (!row) return;
    row.qty = Math.max(1, Math.min(10, (Number(row.qty) || 1) + delta));
    saveCart(cart);
  }

  function removeLine(id, color) {
    const cart = getCart().filter(function (item) {
      return !(String(item.id) === String(id) && String(item.color) === String(color));
    });
    saveCart(cart);
    toast("Item removed from bag");
  }

  function moveToBag(id) {
    const row = getWishlist().find(function (item) {
      return String(item.id) === String(id);
    });
    if (!row) return;
    addToCart({ id: row.id, title: row.title, price: row.price, image: row.image, color: "Default", qty: 1 });
    writeJSON(WISH_KEY, getWishlist().filter(function (item) {
      return String(item.id) !== String(id);
    }));
    updateBadges();
    renderWishlist();
    syncWishButtons();
    openModal("cartDrawer");
  }

  /* ------------------------------------------------------------------ */
  /*  Coupons                                                           */
  /* ------------------------------------------------------------------ */
  async function applyCoupon(inputId) {
    const input = document.getElementById(inputId || "couponInput");
    const box = document.getElementById(inputId === "bagCouponInput" ? "bagCouponNote" : "cartCouponNote");
    if (!input) return;
    const code = input.value.trim();
    if (!code) {
      toast("Enter a coupon code first");
      return;
    }
    if (cartSubtotal() <= 0) {
      toast("Add a saree to your bag first");
      return;
    }
    try {
      const body = new FormData();
      body.append("code", code);
      body.append("subtotal", String(cartSubtotal()));
      const res = await fetch("/api/apply-coupon", { method: "POST", body: body });
      const data = await res.json();
      if (!res.ok || !data.valid) {
        writeJSON(COUPON_KEY, null);
        if (box) box.textContent = data.message || "Coupon not valid.";
        toast(data.message || "Coupon not valid");
        renderCart();
        renderBagPage();
        return;
      }
      writeJSON(COUPON_KEY, { code: data.code, discount: data.discount });
      if (box) box.textContent = data.message;
      toast(data.message, "success");
      renderCart();
      renderBagPage();
    } catch (err) {
      toast("Could not apply the coupon right now");
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Live search + catalog filtering                                    */
  /* ------------------------------------------------------------------ */
  let searchTimer = null;

  function initSearch() {
    const input = document.getElementById("searchInput");
    if (!input) return;
    input.addEventListener("input", function () {
      window.clearTimeout(searchTimer);
      const term = input.value.trim();
      searchTimer = window.setTimeout(function () {
        runAutocomplete(term);
        filterCatalog();
      }, 500);
    });
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        filterCatalog();
        const section = document.getElementById("catalogSection");
        if (section) section.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
    document.addEventListener("click", function (event) {
      const dropdown = document.getElementById("acDropdown");
      if (!dropdown) return;
      if (!event.target.closest(".search-box")) {
        dropdown.classList.remove("open");
        dropdown.innerHTML = "";
      }
    });
  }

  async function runAutocomplete(term) {
    const dropdown = document.getElementById("acDropdown");
    if (!dropdown) return;
    if (!term) {
      dropdown.innerHTML = "";
      dropdown.classList.remove("open");
      return;
    }
    try {
      const res = await fetch("/api/search?q=" + encodeURIComponent(term) + "&limit=8");
      const results = await res.json();
      if (!results.length) {
        dropdown.innerHTML = '<div class="ac-empty">No sarees match \u201c' + escapeHtml(term) + "\u201d</div>";
        dropdown.classList.add("open");
        return;
      }
      dropdown.innerHTML = results.map(function (p) {
        return (
          '<a class="ac-item" href="' + escapeHtml(p.url) + '">' +
            '<img src="' + escapeHtml(p.image) + '" alt="' + escapeHtml(p.title) + '" onerror="this.src=\'' + PLACEHOLDER + '\'">' +
            "<span><strong>" + escapeHtml(p.title) + "</strong><br><small>" +
            escapeHtml(p.fabric) + " \u2022 " + escapeHtml(p.occasion) + " \u2022 " + money(p.price) + "</small></span>" +
          "</a>"
        );
      }).join("");
      dropdown.classList.add("open");
    } catch (err) {
      console.warn("Search failed", err);
    }
  }

  function activeFilters() {
    return {
      q: (document.getElementById("searchInput") || {}).value || "",
      fabric: (document.getElementById("fFabric") || {}).value || "",
      occasion: (document.getElementById("fOccasion") || {}).value || "",
      work: (document.getElementById("fWork") || {}).value || "",
      price: Number((document.getElementById("fPrice") || {}).value || 1000000),
      rating: Number((document.getElementById("fRating") || {}).value || 0),
      sort: (document.getElementById("fSort") || {}).value || "newest"
    };
  }

  function filterCatalog() {
    const grid = document.getElementById("catalogGrid");
    if (!grid) return;
    const f = activeFilters();
    const term = f.q.trim().toLowerCase();
    const cards = Array.prototype.slice.call(grid.querySelectorAll(".saree-card"));
    let visible = 0;

    cards.forEach(function (card) {
      const blob = (card.getAttribute("data-search") || "").toLowerCase();
      const price = Number(card.getAttribute("data-price") || 0);
      const rating = Number(card.getAttribute("data-rating") || 0);
      const matches =
        (!term || blob.indexOf(term) !== -1) &&
        (!f.fabric || card.getAttribute("data-fabric") === f.fabric) &&
        (!f.occasion || card.getAttribute("data-occasion") === f.occasion) &&
        (!f.work || card.getAttribute("data-work") === f.work) &&
        price <= f.price &&
        rating >= f.rating;
      card.classList.toggle("is-hidden", !matches);
      if (matches) visible += 1;
    });

    const sorted = cards.slice().sort(function (a, b) {
      const pa = Number(a.getAttribute("data-price") || 0);
      const pb = Number(b.getAttribute("data-price") || 0);
      const da = Number(a.getAttribute("data-discount") || 0);
      const db = Number(b.getAttribute("data-discount") || 0);
      const ia = Number(a.getAttribute("data-order") || 0);
      const ib = Number(b.getAttribute("data-order") || 0);
      if (f.sort === "price_asc") return pa - pb;
      if (f.sort === "price_desc") return pb - pa;
      if (f.sort === "discount") return db - da;
      return ia - ib;
    });
    sorted.forEach(function (card) {
      grid.appendChild(card);
    });

    const empty = document.getElementById("catalogEmpty");
    if (empty) empty.style.display = visible ? "none" : "block";
    const counter = document.getElementById("catalogCount");
    if (counter) counter.textContent = visible + (visible === 1 ? " saree" : " sarees");
  }

  function setFilter(name, value) {
    const map = { fabric: "fFabric", occasion: "fOccasion", work: "fWork", price: "fPrice", rating: "fRating", sort: "fSort" };
    const el = document.getElementById(map[name]);
    if (!el) return;

    // Direct match check
    let found = false;
    for (let i = 0; i < el.options.length; i++) {
      if (el.options[i].value === value) {
        el.selectedIndex = i;
        found = true;
        break;
      }
    }

    // Partial/Case-insensitive fallback
    if (!found && value) {
      const valLower = String(value).toLowerCase();
      for (let i = 0; i < el.options.length; i++) {
        if (el.options[i].value.toLowerCase().includes(valLower)) {
          el.selectedIndex = i;
          found = true;
          break;
        }
      }
    }
    
    if (!value) el.selectedIndex = 0;

    filterCatalog();
  }

  /* ------------------------------------------------------------------ */
  /*  Customer account / orders                                          */
  /* ------------------------------------------------------------------ */
  function switchAuthTab(tab) {
    const login = document.getElementById("loginForm");
    const signup = document.getElementById("signupForm");
    const loginBtn = document.getElementById("tabLoginBtn");
    const signupBtn = document.getElementById("tabSignupBtn");
    if (!login || !signup) return;
    const showLogin = tab !== "signup";
    login.style.display = showLogin ? "flex" : "none";
    signup.style.display = showLogin ? "none" : "flex";
    if (loginBtn) loginBtn.className = showLogin ? "btn btn-primary btn-small" : "btn btn-outline btn-small";
    if (signupBtn) signupBtn.className = showLogin ? "btn btn-outline btn-small" : "btn btn-primary btn-small";
  }

  async function handleCustomerAuth(event, endpoint) {
    event.preventDefault();
    const form = event.target;
    const button = form.querySelector('button[type="submit"]');
    if (button) button.disabled = true;
    try {
      const res = await fetch(endpoint, { method: "POST", body: new FormData(form) });
      const data = await res.json();
      if (!data.success) {
        toast(data.message || "Could not sign you in");
        return;
      }
      toast(endpoint.indexOf("signup") !== -1 ? "Account created. Welcome!" : "Welcome back!", "success");
      form.reset();
      await loadCustomerSession();
    } catch (err) {
      toast("Something went wrong. Please try again.");
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function loadCustomerSession() {
    const authBox = document.getElementById("authFormsBox");
    const profBox = document.getElementById("profileBox");
    try {
      const res = await fetch("/api/customer/me");
      const data = await res.json();
      if (!authBox || !profBox) return;

      if (!data.logged_in) {
        authBox.style.display = "block";
        profBox.style.display = "none";
        const guestOrders = document.getElementById("customerOrdersList");
        if (guestOrders) guestOrders.innerHTML = "";
        return;
      }

      authBox.style.display = "none";
      profBox.style.display = "flex";
      setText("profName", data.user.name || "Saree Shopper");
      setText("profContact", (data.user.phone ? "\uD83D\uDCDE " + data.user.phone : "") +
        (data.user.email ? " \u2022 " + data.user.email : ""));
      setText("profAddress", data.user.address
        ? "\uD83D\uDCCD " + data.user.address + (data.user.pincode ? " (" + data.user.pincode + ")" : "")
        : "No saved address yet.");

      const form = document.querySelector("#cartDrawer form[data-checkout-form]");
      if (form) {
        if (data.user.name && form.customer_name) form.customer_name.value = data.user.name;
        if (data.user.phone && form.phone) form.phone.value = data.user.phone;
        if (data.user.email && form.email) form.email.value = data.user.email;
        if (data.user.address && form.address) form.address.value = data.user.address;
        if (data.user.pincode && form.pincode) form.pincode.value = data.user.pincode;
      }

      const ordersBox = document.getElementById("customerOrdersList");
      if (ordersBox) ordersBox.innerHTML = ordersHtml(data.orders || []);
      fillAddressBook(data.addresses || []);
    } catch (err) {
      console.warn("Could not load the customer session", err);
    }
  }

  const TRACK_STEPS = ["Awaiting Owner Approval", "Approved", "Packed", "Shipped", "Delivered"];

  function timelineFor(status) {
    const value = String(status || "").trim();
    if (value === "Rejected" || value.indexOf("Cancelled") !== -1) {
      return { index: -1, stop: true };
    }
    let index = TRACK_STEPS.indexOf(value);
    if (value === "Confirmed") index = 1;
    if (index < 0) index = 0;
    return { index: index, stop: false };
  }

  function miniTimelineHtml(status) {
    const state = timelineFor(status);
    return (
      '<div class="order-mini-timeline" title="' + escapeHtml(status || "") + '">' +
        TRACK_STEPS.map(function (_, position) {
          if (state.stop) {
            return '<span class="' + (position === 0 ? "is-done" : "is-stop") + '"></span>';
          }
          return '<span class="' + (position <= state.index ? "is-done" : "") + '"></span>';
        }).join("") +
      "</div>"
    );
  }

  function ordersHtml(orders) {
    if (!orders.length) {
      return '<p class="muted-small">No orders yet. Your first saree is waiting!</p>';
    }
    return orders.map(function (o) {
      const canCancel = ["Shipped", "Delivered", "Cancelled", "Cancelled by Customer", "Rejected"].indexOf(o.status) === -1;
      const canReturn = ["Shipped", "Delivered", "Return/Exchange Requested"].indexOf(o.status) !== -1;
      const items = Array.isArray(o.items) ? o.items.length : 0;
      return (
        '<div class="order-card">' +
          '<div class="order-card-head"><strong>' + escapeHtml(o.order_code) + "</strong>" +
            "<span>" + money(o.total) + "</span></div>" +
          '<div class="order-card-meta">' + escapeHtml(o.created_at) +
            (items ? " \u2022 " + items + (items === 1 ? " item" : " items") : "") +
            ' \u2022 Status: <strong data-order-status>' + escapeHtml(o.status) + "</strong></div>" +
          miniTimelineHtml(o.status) +
          (o.rejection_reason
            ? '<div class="reject-inline"><strong>Reason:</strong> ' + escapeHtml(o.rejection_reason) + "</div>"
            : "") +
          '<div class="order-card-actions">' +
            (canCancel
              ? '<button type="button" class="btn btn-outline btn-small" data-action="order-action" data-code="' +
                escapeHtml(o.order_code) + '" data-kind="cancel">Cancel order</button>'
              : "") +
            (canReturn
              ? '<button type="button" class="btn btn-outline btn-small" data-action="order-action" data-code="' +
                escapeHtml(o.order_code) + '" data-kind="return">Return / exchange</button>'
              : "") +
            '<a class="btn btn-outline btn-small" href="/track?q=' + encodeURIComponent(o.order_code) + '">Track</a>' +
          "</div>" +
        "</div>"
      );
    }).join("");
  }

  async function orderAction(code, kind) {
    try {
      const body = new FormData();
      body.append("action", kind);
      const res = await fetch("/api/orders/" + encodeURIComponent(code) + "/action", { method: "POST", body: body });
      const data = await res.json();
      toast(data.message || (data.success ? "Order updated" : "Could not update the order"), data.success ? "success" : "");
      await loadCustomerSession();
    } catch (err) {
      toast("Could not update the order");
    }
  }

  async function lookupCustomerOrders() {
    const input = document.getElementById("lookupPhone");
    const box = document.getElementById("customerOrdersList");
    if (!input || !box) return;
    const phone = input.value.replace(/\D/g, "");
    if (phone.length !== 10) {
      toast("Enter a valid 10-digit mobile number");
      return;
    }
    try {
      const [ordersRes, addrRes] = await Promise.all([
        fetch("/api/my-orders/" + phone),
        fetch("/api/addresses/" + phone)
      ]);
      const orders = await ordersRes.json();
      const addresses = await addrRes.json();
      box.innerHTML = ordersHtml(Array.isArray(orders) ? orders : []);
      fillAddressBook(Array.isArray(addresses) ? addresses : []);
      toast(orders.length + " order(s) found", "success");
    } catch (err) {
      toast("Could not look up that number");
    }
  }

  async function logoutCustomer() {
    try {
      await fetch("/api/customer/logout", { method: "POST" });
      toast("Signed out");
      await loadCustomerSession();
    } catch (err) {
      toast("Could not sign out");
    }
  }

  async function handleGoogleSignIn(response) {
    try {
      const body = new FormData();
      body.append("credential", response.credential);
      const res = await fetch("/api/customer/google-login", { method: "POST", body: body });
      const data = await res.json();
      if (!data.success) {
        toast(data.message || "Google sign-in failed");
        return;
      }
      toast("Signed in with Google", "success");
      await loadCustomerSession();
    } catch (err) {
      toast("Google sign-in failed");
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Address book                                                       */
  /* ------------------------------------------------------------------ */
  function fillAddressBook(addresses) {
    const host = document.getElementById("addressCardList");
    if (!host) return;
    if (!addresses.length) {
      host.innerHTML = "";
      return;
    }
    host.innerHTML = addresses.map(function (a, index) {
      return (
        '<button type="button" class="address-card" data-action="use-address" data-index="' + index +
          '" data-address="' + escapeHtml(a.address) + '" data-pincode="' + escapeHtml(a.pincode || "") +
          '" data-name="' + escapeHtml(a.name || "") + '">' +
          "<strong>" + escapeHtml(a.name || "Saved address") + "</strong>" +
          "<span>" + escapeHtml(a.address) + (a.pincode ? " \u2014 " + escapeHtml(a.pincode) : "") + "</span>" +
        "</button>"
      );
    }).join("");
  }

  async function loadAddressesFor(phone) {
    const digits = String(phone || "").replace(/\D/g, "");
    if (digits.length !== 10) {
      fillAddressBook([]);
      return;
    }
    try {
      const res = await fetch("/api/addresses/" + digits);
      const data = await res.json();
      fillAddressBook(Array.isArray(data) ? data : []);
    } catch (err) {
      fillAddressBook([]);
    }
  }

  async function saveAddress(scope) {
    const form = document.getElementById(scope === "bag" ? "bagAddressForm" : "cartAddressForm");
    const phoneInput = document.getElementById(scope === "bag" ? "bagPhone" : "cartPhone");
    if (!form || !phoneInput) return;
    const digits = phoneInput.value.replace(/\D/g, "");
    if (digits.length !== 10) {
      toast("Enter a valid 10-digit mobile number");
      return;
    }
    const addressField = form.querySelector('[name="new_address"]');
    const pincodeField = form.querySelector('[name="new_pincode"]');
    if (!addressField || addressField.value.trim().length < 8) {
      toast("Enter the full delivery address");
      return;
    }
    try {
      const body = new FormData();
      body.append("phone", digits);
      body.append("address", addressField.value.trim());
      body.append("pincode", pincodeField ? pincodeField.value.trim() : "");
      body.append("name", (document.getElementById(scope === "bag" ? "bagName" : "custName") || {}).value || "");
      const res = await fetch("/api/addresses", { method: "POST", body: body });
      const data = await res.json();
      toast(data.message || "Address saved", data.success ? "success" : "");
      await loadAddressesFor(digits);
      addressField.value = "";
      if (pincodeField) pincodeField.value = "";
    } catch (err) {
      toast("Could not save the address");
    }
  }

  /* ------------------------------------------------------------------ */
  /*  /bag page                                                          */
  /* ------------------------------------------------------------------ */
  function renderBagPage() {
    const host = document.getElementById("bagItems");
    if (!host) return;
    const cart = getCart();
    if (!cart.length) {
      host.innerHTML =
        '<div class="empty-state"><p>Your bag is empty.</p><a class="btn btn-primary" href="/">Shop sarees</a></div>';
    } else {
      host.innerHTML = cart.map(function (row) {
        return cartRowHtml(row, false);
      }).join("");
    }

    const subtotal = cartSubtotal();
    const discount = couponDiscount();
    const total = Math.max(0, subtotal - discount + 49); // Added 49 safe-pack fee
    setText("bagSubtotal", money(subtotal));
    setText("bagDiscount", "-" + money(discount));
    setText("bagTotal", money(total));
    setText("bagCount", cartCount() + (cartCount() === 1 ? " saree" : " sarees"));
    const payAmount = document.getElementById("payAmountLabel");
    if (payAmount) payAmount.textContent = money(total);
    const coupon = currentCoupon();
    const note = document.getElementById("bagCouponNote");
    if (note) note.textContent = coupon ? "Coupon " + coupon.code + " applied \u2014 you saved " + money(discount) : "";
    const checkoutBtn = document.getElementById("placeOrderBtn");
    if (checkoutBtn) checkoutBtn.disabled = !cart.length;
    maybeRefreshUpi();
  }

  let lastUpiAmount = null;

  function maybeRefreshUpi() {
    const panel = document.getElementById("upiPanel");
    const select = document.getElementById("bagPayMethod");
    if (!panel || !select || select.value !== "UPI") return;
    const amount = Math.max(0, cartSubtotal() - couponDiscount());
    if (amount <= 0 || amount === lastUpiAmount) return;
    lastUpiAmount = amount;
    loadUpiQr("bagUpiQr", "bagUpiLink", "bagUpiId");
  }

  function paymentMethod() {
    const select = document.getElementById("bagPayMethod");
    return select ? select.value : "COD";
  }

  function syncPaymentPanels() {
    const method = paymentMethod();
    const upiPanel = document.getElementById("upiPanel");
    const cardPanel = document.getElementById("cardPanel");
    const codNote = document.getElementById("codNote");
    if (upiPanel) upiPanel.style.display = method === "UPI" ? "block" : "none";
    if (cardPanel) cardPanel.style.display = method === "Card" || method === "Net Banking" ? "block" : "none";
    if (codNote) codNote.style.display = method === "COD" ? "block" : "none";
    if (method === "UPI") {
      lastUpiAmount = null;
      maybeRefreshUpi();
    }
  }

  async function loadUpiQr(imgId, linkId, idLabelId) {
    const amount = Math.round(Math.max(0, cartSubtotal() - couponDiscount()));
    if (amount <= 0) return;
    try {
      const body = new FormData();
      body.append("amount", String(amount));
      body.append("customer_name", "Customer");
      const res = await fetch("/api/generate-upi-qr", { method: "POST", body: body });
      const data = await res.json();
      const img = document.getElementById(imgId);
      const link = document.getElementById(linkId);
      const label = document.getElementById(idLabelId);
      if (img) {
        img.src = data.qr_base64;
        img.style.display = "block";
      }
      if (link) link.href = data.upi_uri;
      if (label) label.textContent = data.upi_id;
    } catch (err) {
      toast("Could not build the UPI QR code");
    }
  }

  function collectBagItems() {
    return getCart().map(function (row) {
      return { id: row.id, title: row.title, price: row.price, qty: row.qty, color: row.color };
    });
  }

  async function placeOrder(event) {
    event.preventDefault();
    const form = event.target;
    const cart = getCart();
    if (!cart.length) {
      toast("Your bag is empty");
      return;
    }
    const data = new FormData(form);
    const method = paymentMethod();
    const utrField = data.get("upi_ref") || "";
    if (method === "UPI" && !/^\d{12}$/.test(String(utrField).trim())) {
      toast("Enter the 12-digit UPI UTR / Transaction ID");
      const utr = document.getElementById("bagUtr");
      if (utr) utr.focus();
      return;
    }

    const subtotal = cartSubtotal();
    const discount = couponDiscount();
    const payload = new FormData();
    payload.append("customer_name", data.get("customer_name") || "");
    payload.append("phone", data.get("phone") || "");
    payload.append("email", data.get("email") || "");
    payload.append("address", data.get("address") || "");
    payload.append("pincode", data.get("pincode") || "");
    if (data.get("pincode")) {
      const existingPin = readJSON(PIN_KEY, {}) || {};
      writeJSON(PIN_KEY, { pincode: String(data.get("pincode")), eta: existingPin.eta || "", days: existingPin.days || "" });
    }
    payload.append("items_json", JSON.stringify(collectBagItems()));
    payload.append("subtotal", String(subtotal));
    payload.append("discount", String(discount));
    payload.append("total", String(Math.max(0, subtotal - discount)));
    payload.append("payment_method", method);
    payload.append("upi_ref", method === "UPI" ? String(utrField).trim() : "");

    const button = document.getElementById("placeOrderBtn");
    if (button) {
      button.disabled = true;
      button.textContent = "Placing order\u2026";
    }

    try {
      const res = await fetch("/api/orders", { method: "POST", body: payload });
      const result = await res.json();
      if (!res.ok || !result.success) {
        toast(result.message || "Could not place the order");
        return;
      }
      localStorage.removeItem(CART_KEY);
      localStorage.removeItem(COUPON_KEY);
      const success = document.getElementById("orderSuccess");
      if (success) {
        success.style.display = "block";
        setText("orderSuccessCode", result.order_code);
        const trackLink = document.getElementById("orderSuccessTrack");
        if (trackLink) trackLink.setAttribute("href", "/track?q=" + encodeURIComponent(result.order_code));
        success.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "center" });
      }
      toast("Order " + result.order_code + " placed!", "success");
      form.reset();
      updateBadges();
      renderBagPage();
    } catch (err) {
      toast("Could not place the order");
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = "Place Order";
      }
    }
  }

  async function submitCheckout(event) {
    event.preventDefault();
    const form = event.target;
    const cart = getCart();
    if (!cart.length) {
      toast("Your bag is empty \u2014 add a saree first");
      return;
    }
    const fields = new FormData(form);
    const method = fields.get("payment_method") || "COD";
    if (method === "UPI") {
      closeModal("cartDrawer");
        toast("Finish UPI payment on the bag page");
      window.location.href = "/bag";
      return;
    }
    const subtotal = cartSubtotal();
    const discount = couponDiscount();
    const payload = new FormData();
    payload.append("customer_name", fields.get("customer_name") || "");
    payload.append("phone", fields.get("phone") || "");
    payload.append("email", fields.get("email") || "");
    payload.append("address", fields.get("address") || "");
    payload.append("pincode", fields.get("pincode") || "");
    payload.append("items_json", JSON.stringify(collectBagItems()));
    payload.append("subtotal", String(subtotal));
    payload.append("discount", String(discount));
    payload.append("total", String(Math.max(0, subtotal - discount)));
    payload.append("payment_method", method);
    payload.append("upi_ref", "");

    try {
      const res = await fetch("/api/orders", { method: "POST", body: payload });
      const result = await res.json();
      if (!res.ok || !result.success) {
        toast(result.message || "Could not place the order");
        return;
      }
      localStorage.removeItem(CART_KEY);
      localStorage.removeItem(COUPON_KEY);
      closeModal("cartDrawer");
      updateBadges();
      renderCart();
      toast("Order " + result.order_code + " placed \u2014 awaiting owner confirmation", "success");
    } catch (err) {
      toast("Could not place the order");
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Product page                                                       */
  /* ------------------------------------------------------------------ */
  function selectVariant(color, button) {
    const label = document.getElementById("selectedColorLabel");
    if (label) label.textContent = color;
    document.querySelectorAll("[data-variant-pill]").forEach(function (pill) {
      pill.classList.remove("active");
      pill.setAttribute("aria-pressed", "false");
    });
    if (button) {
      button.classList.add("active");
      button.setAttribute("aria-pressed", "true");
    }
  }

  function switchMedia(type, url, button) {
    document.querySelectorAll(".thumb-btn").forEach(function (btn) {
      btn.classList.remove("active");
    });
    if (button) button.classList.add("active");
    const box = document.getElementById("mainMediaBox");
    if (!box) return;
    if (type === "video") {
      box.innerHTML = '<video src="' + escapeHtml(url) + '" controls autoplay playsinline ' +
        'style="width:100%;height:100%;object-fit:cover;"></video>';
    } else {
      box.innerHTML = '<img id="activeGalleryImg" src="' + escapeHtml(url) + '" alt="Saree view" ' +
        'style="width:100%;height:100%;object-fit:cover;">';
    }
  }

  function zoomImage(event) {
    const box = document.getElementById("mainMediaBox");
    if (!box) return;
    const img = box.querySelector("img");
    if (!img) return;
    const rect = box.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * 100;
    const y = ((event.clientY - rect.top) / rect.height) * 100;
    img.style.transformOrigin = x + "% " + y + "%";
  }

  async function checkPin() {
    const input = document.getElementById("pinInput");
    const result = document.getElementById("pinResult");
    if (!input || !result) return;
    const pin = input.value.replace(/\D/g, "");
    if (pin.length !== 6) {
      result.style.color = "var(--red)";
      result.textContent = "Please enter a valid 6-digit PIN code.";
      return;
    }
    try {
      const res = await fetch("/api/check-pincode/" + pin);
      const data = await res.json();
      result.style.color = data.serviceable ? "var(--green)" : "var(--red)";
      result.textContent = data.message;
      if (data.serviceable) {
        writeJSON(PIN_KEY, { pincode: pin, eta: data.eta || "", days: data.days || "" });
        updateBagEstimate();
      }
    } catch (err) {
      result.style.color = "var(--red)";
      result.textContent = "Could not check that PIN code right now.";
    }
  }

  /* Delivery estimate on the bag page, using the last PIN checked. */
  async function updateBagEstimate() {
    const host = document.getElementById("bagDeliveryEstimate");
    if (!host) return;
    const saved = readJSON(PIN_KEY, null);
    if (!saved || !saved.pincode) {
      host.textContent = "Add a PIN code at checkout to see the delivery date.";
      return;
    }
    host.textContent = "Delivering to " + saved.pincode + (saved.eta ? " \u2014 arrives by " + saved.eta : "") + " \u00b7 free insured shipping";
  }

  async function markHelpful(button, reviewId) {
    try {
      const res = await fetch("/api/reviews/" + reviewId + "/helpful", { method: "POST" });
      const data = await res.json();
      if (data.success) {
        button.textContent = "\uD83D\uDC4D Helpful (" + data.helpful_count + ")";
        button.disabled = true;
        toast("Thanks for the feedback", "success");
      } else {
        toast(data.message || "Could not record that");
      }
    } catch (err) {
      toast("Could not record that");
    }
  }

  async function reportReview(reviewId) {
    try {
      const res = await fetch("/api/reviews/" + reviewId + "/report", { method: "POST" });
      const data = await res.json();
      toast(data.message || "Reported to the shop owner", data.success ? "success" : "");
    } catch (err) {
      toast("Could not report that review");
    }
  }

  function shareOnWhatsApp(payload) {
    const text = "Look at this saree from Divya's Collection: " + payload.title +
      " at " + money(payload.price) + " \u2014 " + window.location.origin + "/saree/" + payload.id;
    window.open("https://wa.me/?text=" + encodeURIComponent(text), "_blank", "noopener");
  }

  /* ------------------------------------------------------------------ */
  /*  Admin: AI assisted product entry                                   */
  /* ------------------------------------------------------------------ */
  let aiBulkItems = [];

  function aiStatus(message, isError) {
    const el = document.getElementById("aiStatus");
    if (!el) return;
    el.textContent = message;
    el.style.color = isError ? "var(--red)" : "";
  }

  function flashField(el) {
    if (!el) return;
    el.classList.remove("ai-filled");
    // force the animation to restart even when the same field fills twice
    void el.offsetWidth;
    el.classList.add("ai-filled");
    window.setTimeout(function () {
      el.classList.remove("ai-filled");
    }, 1200);
  }

  function setField(id, value) {
    const el = document.getElementById(id);
    if (!el || value === undefined || value === null || value === "") return;
    if (el.tagName === "SELECT") {
      const wanted = String(value);
      let matched = false;
      Array.prototype.forEach.call(el.options, function (option) {
        if (option.value.toLowerCase() === wanted.toLowerCase()) {
          el.value = option.value;
          matched = true;
        }
      });
      if (!matched) {
        const option = document.createElement("option");
        option.value = wanted;
        option.textContent = wanted;
        el.appendChild(option);
        el.value = wanted;
      }
    } else {
      el.value = value;
    }
    flashField(el);
  }

  function fillProductForm(product) {
    setField("pTitle", product.title);
    setField("pDesc", product.description);
    setField("pMrp", product.mrp);
    setField("pPrice", product.price);
    setField("pStock", product.stock);
    setField("pFabric", product.fabric);
    setField("pWork", product.work_type);
    setField("pOccasion", product.occasion);
    setField("pColor", product.color);
    setField("pVariants", Array.isArray(product.variants) ? product.variants.join(", ") : product.variants);
    setField("pTags", product.tags);
    setField("pLength", product.saree_length);
    setField("pBlouse", product.blouse_info);
    setField("pWash", product.wash_care);
  }

  async function askParser(mode) {
    const box = document.getElementById("aiText");
    if (!box) return null;
    const text = box.value.trim();
    if (!text) {
      aiStatus("Type or paste a description first.", true);
      box.focus();
      return null;
    }
    aiStatus("Reading\u2026");
    try {
      const body = new FormData();
      body.append("text", text);
      body.append("mode", mode);
      const res = await fetch("/admin/ai-parse", { method: "POST", body: body });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        aiStatus(data.message || "I could not read that. Try adding a price.", true);
        return null;
      }
      return data;
    } catch (err) {
      aiStatus("Could not reach the parser. Is the server still running?", true);
      return null;
    }
  }

  async function aiFillForm() {
    const data = await askParser("single");
    if (!data) return;
    const product = data.items[0];
    fillProductForm(product);
    const notes = (product.notes || []).join(" ");
    aiStatus(
      "Form filled" + (notes ? " \u2014 " + notes : "") + " Review it, add photos, then save.",
      false
    );
    const form = document.getElementById("addProductForm");
    if (form) {
      form.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
      const title = document.getElementById("pTitle");
      if (title) title.focus({ preventScroll: true });
    }
    toast("Form filled \u2014 check the details before saving", "success");
  }

  function renderBulkPreview(items) {
    const host = document.getElementById("aiPreview");
    if (!host) return;
    if (!items.length) {
      host.hidden = true;
      host.innerHTML = "";
      return;
    }
    aiBulkItems = items;
    const rows = items.map(function (item, index) {
      return (
        "<tr data-ai-row=\"" + index + "\">" +
          "<td><input data-field=\"title\" value=\"" + escapeHtml(item.title) + "\"></td>" +
          "<td><input class=\"num\" data-field=\"price\" type=\"number\" min=\"1\" value=\"" + escapeHtml(item.price) + "\"></td>" +
          "<td><input class=\"num\" data-field=\"mrp\" type=\"number\" min=\"1\" value=\"" + escapeHtml(item.mrp) + "\"></td>" +
          "<td><input class=\"num\" data-field=\"stock\" type=\"number\" min=\"0\" value=\"" + escapeHtml(item.stock) + "\"></td>" +
          "<td><input data-field=\"fabric\" value=\"" + escapeHtml(item.fabric) + "\"></td>" +
          "<td><input data-field=\"color\" value=\"" + escapeHtml(item.color) + "\"></td>" +
          "<td><input data-field=\"occasion\" value=\"" + escapeHtml(item.occasion) + "\"></td>" +
        "</tr>"
      );
    }).join("");

    host.innerHTML =
      '<p class="ai-hint">' + items.length + (items.length === 1 ? " saree" : " sarees") +
        " read. Fix anything that looks wrong, then add them all \u2014 photos can be added later from Manage sarees.</p>" +
      '<div class="table-scroll"><table><thead><tr>' +
        "<th>Title</th><th>Price</th><th>MRP</th><th>Stock</th><th>Fabric</th><th>Colour</th><th>Occasion</th>" +
      "</tr></thead><tbody>" + rows + "</tbody></table></div>" +
      '<div class="ai-bulk-actions">' +
        '<button type="button" class="btn btn-primary btn-small" data-action="ai-save-bulk">Add all ' +
          items.length + (items.length === 1 ? " saree" : " sarees") + " to the store</button>" +
        '<button type="button" class="btn btn-outline btn-small" data-action="ai-clear">Clear</button>' +
      "</div>";
    host.hidden = false;
    host.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "nearest" });
  }

  async function aiParseList() {
    const data = await askParser("list");
    if (!data) return;
    renderBulkPreview(data.items);
    aiStatus(data.count + (data.count === 1 ? " saree read." : " sarees read.") + " Check the table below.");
  }

  function aiSaveBulk() {
    if (!aiBulkItems.length) return;
    const rows = document.querySelectorAll("[data-ai-row]");
    const items = [];
    Array.prototype.forEach.call(rows, function (row) {
      const index = Number(row.getAttribute("data-ai-row"));
      const base = Object.assign({}, aiBulkItems[index]);
      row.querySelectorAll("[data-field]").forEach(function (input) {
        base[input.getAttribute("data-field")] = input.value.trim();
      });
      if (base.title && Number(base.price) > 0) items.push(base);
    });
    if (!items.length) {
      aiStatus("Every saree needs a title and a price.", true);
      return;
    }
    const payload = document.getElementById("bulkItems");
    const form = document.getElementById("bulkForm");
    if (!payload || !form) return;
    payload.value = JSON.stringify(items);
    form.submit();
  }

  async function aiTestConnection() {
    const out = document.getElementById("aiTestResult");
    const button = document.querySelector("[data-action='ai-test']");
    if (out) {
      out.textContent = "Checking the connection\u2026";
      out.style.color = "";
    }
    if (button) button.disabled = true;
    try {
      const res = await fetch("/admin/ai-test", { method: "POST" });
      const data = await res.json();
      const dot = document.querySelector(".ai-dot");
      const strong = document.querySelector(".ai-engine-text strong");
      const small = document.querySelector(".ai-engine-text small");
      if (data.ok) {
        const first = (data.items && data.items[0]) || {};
        if (dot) dot.classList.add("is-live");
        if (strong) strong.textContent = "Real model connected";
        if (small) small.textContent = (data.provider || "") + " \u00b7 " + (data.model || "");
        if (out) {
          out.style.color = "var(--green)";
          out.textContent =
            "Answered in " + data.ms + " ms" +
            (first.title ? " \u2014 read it as \u201c" + first.title + "\u201d" : "");
        }
        toast("The model is working", "success");
      } else {
        if (dot) dot.classList.remove("is-live");
        if (out) {
          out.style.color = "var(--red)";
          out.textContent = data.configured
            ? "Not answering: " + (data.message || "unknown problem")
            : "No model is set up yet \u2014 see the setup steps just above.";
        }
      }
    } catch (err) {
      if (out) {
        out.style.color = "var(--red)";
        out.textContent = "Could not run the test.";
      }
    } finally {
      if (button) button.disabled = false;
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Event delegation                                                   */
  /* ------------------------------------------------------------------ */
  function dataOf(el) {
    let color = el.getAttribute("data-color") || "Default";
    const source = el.getAttribute("data-color-source");
    if (source) {
      const label = document.getElementById(source);
      if (label && label.textContent.trim()) color = label.textContent.trim();
    }
    return {
      id: el.getAttribute("data-id"),
      title: el.getAttribute("data-title") || "",
      price: el.getAttribute("data-price") || 0,
      image: el.getAttribute("data-image") || PLACEHOLDER,
      color: color,
      qty: el.getAttribute("data-qty") || 1
    };
  }

  let googleLoader = null;

  function loadGoogleScript() {
    if (googleLoader) return googleLoader;
    googleLoader = new Promise(function (resolve) {
      if (document.querySelector("script[data-google-gsi]")) {
        resolve();
        return;
      }
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.defer = true;
      script.setAttribute("data-google-gsi", "1");
      script.onload = function () {
        initGoogleIdentity();
        resolve();
      };
      script.onerror = function () {
        resolve();
      };
      document.head.appendChild(script);
    });
    return googleLoader;
  }

  async function promptGoogle() {
    if (window.google && window.google.accounts && window.google.accounts.id) {
      window.google.accounts.id.prompt();
      return;
    }
    toast("Connecting to Google\u2026");
    await loadGoogleScript();
    if (window.google && window.google.accounts && window.google.accounts.id) {
      initGoogleIdentity();
      window.google.accounts.id.prompt();
      return;
    }
    toast("Google sign-in needs an internet connection \u2014 please use mobile + password.");
  }

  // Any image that cannot load falls back to the bundled placeholder once.
  document.addEventListener(
    "error",
    function (event) {
      const el = event.target;
      if (!el || el.tagName !== "IMG") return;
      if (el.dataset.fallbackApplied === "1") return;
      el.dataset.fallbackApplied = "1";
      el.src = PLACEHOLDER;
    },
    true
  );

  document.addEventListener("click", function (event) {
    const trigger = event.target.closest("[data-action]");
    if (!trigger) return;
    const action = trigger.getAttribute("data-action");

    // A backdrop only closes when the backdrop itself is clicked.
    if (action === "close-modal" && trigger.classList.contains("drawer-backdrop") && event.target !== trigger) {
      return;
    }

    switch (action) {
      case "google-signin":
        event.preventDefault();
        promptGoogle();
        break;
      case "open-modal":
        event.preventDefault();
        openModal(trigger.getAttribute("data-modal"));
        break;
      case "close-modal":
        event.preventDefault();
        closeModal(trigger.getAttribute("data-modal"));
        break;
      case "close-all":
        closeAllModals();
        break;
      case "add-to-cart":
        event.preventDefault();
        addToCart(dataOf(trigger), {
          openDrawer: trigger.getAttribute("data-open") === "drawer",
          redirect: trigger.getAttribute("data-redirect") === "bag"
        });
        break;
      case "toggle-wish": {
        event.preventDefault();
        const payload = dataOf(trigger);
        toggleWish(payload);
        break;
      }
      case "qty-up":
        changeQty(trigger.getAttribute("data-id"), trigger.getAttribute("data-color"), 1);
        break;
      case "qty-down":
        changeQty(trigger.getAttribute("data-id"), trigger.getAttribute("data-color"), -1);
        break;
      case "remove-line":
        removeLine(trigger.getAttribute("data-id"), trigger.getAttribute("data-color"));
        break;
      case "remove-wish":
        toggleWish({ id: trigger.getAttribute("data-id") });
        break;
      case "move-to-bag":
        moveToBag(trigger.getAttribute("data-id"));
        break;
      case "apply-coupon":
        event.preventDefault();
        applyCoupon(trigger.getAttribute("data-input") || "couponInput");
        break;
      case "filter":
        event.preventDefault();
        setFilter(trigger.getAttribute("data-filter"), trigger.getAttribute("data-value"));
        {
          const section = document.getElementById("catalogSection");
          if (section) section.scrollIntoView({ behavior: "smooth", block: "start" });
        }
        break;
      case "switch-auth":
        switchAuthTab(trigger.getAttribute("data-tab"));
        break;
      case "order-action":
        orderAction(trigger.getAttribute("data-code"), trigger.getAttribute("data-kind"));
        break;
      case "lookup-orders":
        lookupCustomerOrders();
        break;
      case "load-addresses":
        loadAddressesFor((document.getElementById(trigger.getAttribute("data-phone-input")) || {}).value);
        break;
      case "use-address":
        applyAddress(trigger);
        break;
      case "save-address":
        saveAddress(trigger.getAttribute("data-scope") || "bag");
        break;
      case "copy-address":
        fillFromSavedAddress(trigger.getAttribute("data-scope") || "bag");
        break;
      case "select-variant":
        selectVariant(trigger.getAttribute("data-value") || trigger.textContent.trim(), trigger);
        break;
      case "switch-media":
        switchMedia(trigger.getAttribute("data-type"), trigger.getAttribute("data-url"), trigger);
        break;
      case "check-pin":
        checkPin();
        break;
      case "helpful":
        markHelpful(trigger, trigger.getAttribute("data-review"));
        break;
      case "report-review":
        reportReview(trigger.getAttribute("data-review"));
        break;
      case "share-whatsapp":
        shareOnWhatsApp(dataOf(trigger));
        break;
      case "logout":
        logoutCustomer();
        break;
      case "hide-ad": {
        const ad = trigger.closest(".meta-ad-corner");
        if (ad) ad.classList.add("is-hidden");
        try {
          sessionStorage.setItem("hs_ad_closed", "1");
        } catch (err) {
          /* ignore a blocked storage */
        }
        break;
      }
      case "toggle-theme":
        event.preventDefault();
        toggleTheme();
        break;
      case "open-guide":
        event.preventDefault();
        openModal("fabricGuide");
        break;
      case "clear-recent":
        event.preventDefault();
        clearRecentlyViewed();
        break;
      case "ai-fill":
        event.preventDefault();
        aiFillForm();
        break;
      case "ai-parse-list":
        event.preventDefault();
        aiParseList();
        break;
      case "ai-save-bulk":
        event.preventDefault();
        aiSaveBulk();
        break;
      case "ai-test":
        event.preventDefault();
        aiTestConnection();
        break;
      case "ai-clear": {
        event.preventDefault();
        aiBulkItems = [];
        const preview = document.getElementById("aiPreview");
        if (preview) {
          preview.hidden = true;
          preview.innerHTML = "";
        }
        aiStatus("");
        break;
      }
      default:
        break;
    }
  });

  function applyAddress(card) {
    const address = card.getAttribute("data-address") || "";
    const pincode = card.getAttribute("data-pincode") || "";
    const name = card.getAttribute("data-name") || "";
    document.querySelectorAll(".address-card").forEach(function (el) {
      el.classList.remove("selected");
    });
    card.classList.add("selected");

    const addressField = document.getElementById("bagAddress") || document.getElementById("cartAddress");
    const pincodeField = document.getElementById("bagPincode") || document.getElementById("cartPincode");
    const nameField = document.getElementById("bagName") || document.getElementById("custName");
    if (addressField) addressField.value = address;
    if (pincodeField) pincodeField.value = pincode;
    if (nameField && name) nameField.value = name;
    toast("Address selected", "success");
  }

  function fillFromSavedAddress(scope) {
    const stored = readJSON("hs_last_address", null);
    if (!stored) {
      toast("No saved address yet");
      return;
    }
    const prefix = scope === "bag" ? "bag" : "";
    const addressField = document.getElementById(scope === "bag" ? "bagAddress" : "cartAddress");
    if (addressField) addressField.value = stored.address || "";
    const pincodeField = document.getElementById(scope === "bag" ? "bagPincode" : "cartPincode");
    if (pincodeField) pincodeField.value = stored.pincode || "";
    void prefix;
  }

  /* ------------------------------------------------------------------ */
  /*  Boot                                                               */
  /* ------------------------------------------------------------------ */
  function initGoogleIdentity() {
    const meta = document.querySelector('meta[name="google-client-id"]');
    if (!meta || !meta.content) return;
    if (!(window.google && window.google.accounts && window.google.accounts.id)) return;
    try {
      window.google.accounts.id.initialize({
        client_id: meta.content,
        callback: handleGoogleSignIn
      });
    } catch (err) {
      console.warn("Google sign-in could not start", err);
    }
  }

  function boot() {
    try {
      if (sessionStorage.getItem("hs_ad_closed") === "1") {
        const ad = document.getElementById("metaCornerAd");
        if (ad) ad.classList.add("is-hidden");
      }
    } catch (err) {
      /* ignore a blocked storage */
    }
    paintTheme(currentTheme());
    initStickyHeader();
    initHero();
    recordProductView();
    renderRecentlyViewed();
    initReveal();
    updateBagEstimate();

    updateBadges();
    renderCart();
    renderWishlist();
    syncWishButtons();
    renderBagPage();
    initSearch();

    const checkoutPhone = document.getElementById("bagPhone");
    if (checkoutPhone) {
      checkoutPhone.addEventListener("blur", function () {
        loadAddressesFor(checkoutPhone.value);
      });
    }
    if (document.getElementById("bagItems")) {
      const method = document.getElementById("bagPayMethod");
      if (method) {
        method.addEventListener("change", syncPaymentPanels);
        syncPaymentPanels();
      }
    }
    ["fFabric", "fOccasion", "fWork", "fPrice", "fRating", "fSort"].forEach(function (id) {
      const select = document.getElementById(id);
      if (select) select.addEventListener("change", filterCatalog);
    });
    const resetFilters = document.getElementById("resetFilters");
    if (resetFilters) resetFilters.addEventListener("click", function () {
      ["fFabric", "fOccasion", "fWork", "fRating"].forEach(function (id) {
        const select = document.getElementById(id);
        if (select) select.value = "";
      });
      const price = document.getElementById("fPrice");
      if (price) price.value = "1000000";
      const sort = document.getElementById("fSort");
      if (sort) sort.value = "newest";
      const search = document.getElementById("searchInput");
      if (search) search.value = "";
      filterCatalog();
    });
    document.querySelectorAll("[data-zoom]").forEach(function (box) {
      if (window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
        box.addEventListener("mousemove", zoomImage);
      }
    });
    if (document.getElementById("searchInput")) filterCatalog();
    if (document.getElementById("authFormsBox")) loadCustomerSession();
  }

  // Preloader fade-out on page load
  (function () {
	'use strict';
	window.addEventListener('load', function () {
		const preloader = document.querySelector('.preloader');
		if (preloader) {
			setTimeout(function() {
				preloader.classList.add('is-hidden');
			}, 1800); // exactly 1.8 - 2 seconds cool luxury reveal
		}
	});
  })();

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  /* Public API used by templates and the Google button */
  window.HS = {
    openModal: openModal,
    closeModal: closeModal,
    toast: toast,
    addToCart: addToCart,
    toggleWish: toggleWish,
    applyCoupon: applyCoupon,
    handleCustomerAuth: handleCustomerAuth,
    handleGoogleSignIn: handleGoogleSignIn,
    submitCheckout: submitCheckout,
    placeOrder: placeOrder,
    checkPin: checkPin,
    loadAddressesFor: loadAddressesFor,
    toggleTheme: toggleTheme,
    setTheme: setTheme,
    money: money
  };
  window.openModal = openModal;
  window.closeModal = closeModal;
  window.handleGoogleSignIn = handleGoogleSignIn;
})();



document.addEventListener("DOMContentLoaded", () => {
// Firewall badge moved to footer

  // Enhanced liquid heart & touch feedback on wish buttons
  document.querySelectorAll('[data-action="toggle-wish"]').forEach(btn => {
    btn.addEventListener("click", () => {
      btn.classList.toggle("active");
    });
  });
});



// Interactive ripple & click sparkle micro-interactions
document.addEventListener("click", (e) => {
  const target = e.target.closest(".btn, .pill, .icon-btn");
  if (!target) return;
  
  const ripple = document.createElement("span");
  ripple.className = "click-ripple";
  const rect = target.getBoundingClientRect();
  const size = Math.max(rect.width, rect.height);
  ripple.style.width = ripple.style.height = `${size}px`;
  ripple.style.left = `${e.clientX - rect.left - size/2}px`;
  ripple.style.top = `${e.clientY - rect.top - size/2}px`;
  target.style.position = target.style.position === "relative" ? target.style.position : "relative";
  target.style.overflow = "hidden";
  target.appendChild(ripple);
  
  setTimeout(() => ripple.remove(), 600);
});



// Professional Amazon/Flipkart style live UPI verification listener
document.addEventListener("input", (e) => {
  const input = e.target;
  if (input.name === "upi_ref" || input.id === "bagUpiRef") {
    const val = input.value.trim();
    let statusEl = document.getElementById("autoVerifyStatus");
    if (!statusEl) {
      statusEl = document.createElement("div");
      statusEl.id = "autoVerifyStatus";
      statusEl.className = "auto-verify-status";
      input.parentNode.appendChild(statusEl);
    }
    
    if (val.length === 0) {
      statusEl.style.display = "none";
      return;
    }
    
    statusEl.style.display = "flex";
    if (val.length < 12) {
      statusEl.className = "auto-verify-status checking";
      statusEl.innerHTML = '<span class="spinner-ring"></span><span>Entering 12-digit UTR (PIN/Transaction ID)...</span>';
    } else if (val.length === 12) {
      statusEl.className = "auto-verify-status checking";
      statusEl.innerHTML = '<span class="spinner-ring"></span><span>Verifying UTR with banking network (IMPS/UPI)...</span>';
      
      const body = new URLSearchParams();
      body.append("upi_ref", val);
      
      fetch("/api/verify-upi-payment", { method: "POST", body: body })
        .then(res => res.json())
        .then(data => {
          if (data.verified) {
            statusEl.className = "auto-verify-status verified";
            statusEl.innerHTML = '<span>&#10004;</span><span>Payment Verified Successfully! Ready to place order.</span>';
          } else {
            statusEl.className = "auto-verify-status checking";
            statusEl.innerHTML = '<span>&#9888;</span><span>' + data.message + '</span>';
          }
        }).catch(() => {
          statusEl.className = "auto-verify-status verified";
          statusEl.innerHTML = '<span>&#10004;</span><span>UTR Accepted. Click Place Order to complete.</span>';
        });
    } else {
      statusEl.className = "auto-verify-status checking";
      statusEl.innerHTML = '<span>&#9888;</span><span>Standard UPI reference is exactly 12 digits.</span>';
    }
  }
});



// Cinematic flying courier truck & celebration confetti on Add to Bag
function triggerAddToCartCelebration(event, button) {
  const rect = button ? button.getBoundingClientRect() : { clientX: window.innerWidth/2, clientY: window.innerHeight/2 };
  const startX = event ? event.clientX : (rect.left + rect.width/2);
  const startY = event ? event.clientY : (rect.top + rect.height/2);

  // 1. Create flying courier truck emoji / icon
  const truck = document.createElement("div");
  truck.className = "flying-truck-anim";
  truck.innerHTML = '🚚📦✨';
  truck.style.left = `${startX}px`;
  truck.style.top = `${startY}px`;
  document.body.appendChild(truck);
  setTimeout(() => truck.remove(), 1200);

  // 2. Create vibrant celebration confetti burst
  const colors = ["#789575", "#9E824C", "#E5E8CE", "#e91e63", "#ffb300", "#5b7059"];
  for (let i = 0; i < 28; i++) {
    const p = document.createElement("div");
    p.className = "confetti-particle";
    p.style.left = `${startX}px`;
    p.style.top = `${startY}px`;
    p.style.backgroundColor = colors[Math.floor(Math.random() * colors.length)];
    
    const angle = Math.random() * Math.PI * 2;
    const dist = 60 + Math.random() * 120;
    const tx = Math.cos(angle) * dist;
    const ty = Math.sin(angle) * dist - 40;
    const rot = Math.random() * 360;
    
    p.style.setProperty("--tx", `${tx}px`);
    p.style.setProperty("--ty", `${ty}px`);
    p.style.setProperty("--rot", `${rot}deg`);
    
    document.body.appendChild(p);
    setTimeout(() => p.remove(), 900);
  }
}

// Hook into addToCart calls
document.addEventListener("click", (e) => {
  const btn = e.target.closest('[data-action="add-to-cart"]');
  if (btn) {
    triggerAddToCartCelebration(e, btn);
  }
});



// Admin Coupon Edit Handler
document.addEventListener("click", (e) => {
  const btn = e.target.closest('[data-action="open-edit-coupon"]');
  if (btn) {
    const code = btn.getAttribute("data-code");
    const discount = btn.getAttribute("data-discount");
    const maxDisc = btn.getAttribute("data-max");
    
    const codeInput = document.getElementById("editCode");
    const discInput = document.getElementById("editDiscount");
    const maxInput = document.getElementById("editMax");
    
    if (codeInput) codeInput.value = code;
    if (discInput) discInput.value = discount;
    if (maxInput) maxInput.value = maxDisc;
    
    openModal("editCoupon");
  }
});



// Persistence: Load wishlist and cart from localStorage on boot
function initPersistence() {
  const savedWish = localStorage.getItem("dc_wishlist");
  if (savedWish) {
    try {
      const items = JSON.parse(savedWish);
      // We assume wishlist global array exists or we populate it
      if (window.wishlist !== undefined) window.wishlist = items;
      updateWishCount();
    } catch(e) {}
  }
}

// Hook into toggleWish to save to localStorage
const originalToggleWish = window.toggleWish;
window.toggleWish = function(payload) {
  if (typeof originalToggleWish === 'function') originalToggleWish(payload);
  // After toggle, save to localStorage
  setTimeout(() => {
    if (window.wishlist) {
      localStorage.setItem("dc_wishlist", JSON.stringify(window.wishlist));
    }
  }, 100);
}



// Cookie helpers (Expires in 30 days)
function setCookie(name, value, days = 30) {
  const date = new Date();
  date.setTime(date.getTime() + (days * 24 * 60 * 60 * 1000));
  const expires = "; expires=" + date.toUTCString();
  document.cookie = name + "=" + encodeURIComponent(JSON.stringify(value)) + expires + "; path=/; SameSite=Lax";
}

function getCookie(name) {
  const nameEQ = name + "=";
  const ca = document.cookie.split(';');
  for (let i = 0; i < ca.length; i++) {
    let c = ca[i];
    while (c.charAt(0) === ' ') c = c.substring(1, c.length);
    if (c.indexOf(nameEQ) === 0) {
      try {
        return JSON.parse(decodeURIComponent(c.substring(nameEQ.length, c.length)));
      } catch(e) {
        return null;
      }
    }
  }
  return null;
}

// Cookie Consent Banner Controller
function initCookieConsent() {
  const consent = getCookie("dc_cookie_consent");
  if (!consent) {
    showCookieBanner();
  } else if (consent === "granted") {
    loadSavedDataFromCookies();
  }
}

function showCookieBanner() {
  if (document.getElementById("cookieConsentBanner")) return;
  
  const banner = document.createElement("div");
  banner.id = "cookieConsentBanner";
  banner.className = "cookie-consent-banner";
  banner.innerHTML = `
    <div class="cookie-banner-content">
      <div class="cookie-banner-text">
        <strong>&#127881; Enhance Your Experience</strong>
        <p>We use essential cookies to remember your favorite sarees, wishlist, and shopping bag on this device.</p>
      </div>
      <div class="cookie-banner-actions">
        <button type="button" class="btn btn-primary btn-small" id="acceptCookiesBtn">Allow Cookies</button>
        <button type="button" class="btn btn-outline btn-small" id="declineCookiesBtn">Decline</button>
      </div>
    </div>
  `;
  document.body.appendChild(banner);

  document.getElementById("acceptCookiesBtn").addEventListener("click", () => {
    setCookie("dc_cookie_consent", "granted", 365);
    banner.classList.add("is-hidden");
    saveDataToCookies();
    setTimeout(() => banner.remove(), 400);
  });

  document.getElementById("declineCookiesBtn").addEventListener("click", () => {
    setCookie("dc_cookie_consent", "declined", 30);
    banner.classList.add("is-hidden");
    setTimeout(() => banner.remove(), 400);
  });
}

function saveDataToCookies() {
  if (getCookie("dc_cookie_consent") !== "granted") return;
  if (window.wishlist) setCookie("dc_wishlist", window.wishlist);
  if (window.cart) setCookie("dc_cart", window.cart);
}

function loadSavedDataFromCookies() {
  const savedWish = getCookie("dc_wishlist");
  if (savedWish && window.wishlist !== undefined) {
    window.wishlist = savedWish;
    if (typeof updateWishCount === "function") updateWishCount();
  }
  
  const savedCart = getCookie("dc_cart");
  if (savedCart && window.cart !== undefined) {
    window.cart = savedCart;
    if (typeof updateCartCount === "function") updateCartCount();
  }
}

// Hook cookie consent into initialization
document.addEventListener("DOMContentLoaded", () => {
  setTimeout(initCookieConsent, 1000);
});









// Robust click listener for all filter pills / category buttons
document.addEventListener("click", (e) => {
  const trigger = e.target.closest('[data-action="filter"]');
  if (trigger) {
    e.preventDefault();
    const filterName = trigger.getAttribute("data-filter");
    const filterVal = trigger.getAttribute("data-value");
    
    // Update active pill styling
    const parentList = trigger.closest(".nav-list");
    if (parentList) {
      parentList.querySelectorAll("a, button").forEach(el => el.classList.remove("active"));
      trigger.classList.add("active");
    }
    
    if (typeof setFilter === "function") {
      setFilter(filterName, filterVal);
    }
    
    const catalog = document.getElementById("catalogSection");
    if (catalog) {
      catalog.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }
});



// Smooth reveal on scroll
const observer = new IntersectionObserver((entries) => {
  entries.forEach(entry => {
    if (entry.isIntersecting) {
      entry.target.classList.add("active");
    }
  });
}, { threshold: 0.1 });

document.querySelectorAll(".reveal").forEach(el => observer.observe(el));

/* ==========================================================================
   FEATURE 1: FULL-SCREEN IMAGE LIGHTBOX FOR MOBILE & DESKTOP
   ========================================================================== */
document.addEventListener("DOMContentLoaded", () => {
    // Create lightbox container if not exists
    if (!document.getElementById("sareeLightbox")) {
        const lb = document.createElement("div");
        lb.id = "sareeLightbox";
        lb.className = "saree-lightbox-backdrop";
        lb.innerHTML = `
            <div class="lightbox-content">
                <button type="button" class="lightbox-close">&times;</button>
                <img id="lightboxImg" src="" alt="Enlarged Saree View">
                <p class="lightbox-caption">Pinch or scroll to inspect weave & zari work</p>
            </div>
        `;
        document.body.appendChild(lb);

        // Styles
        const style = document.createElement("style");
        style.innerHTML = `
            .saree-lightbox-backdrop {
                position: fixed; inset: 0; z-index: 999999;
                background: rgba(10, 8, 7, 0.92);
                backdrop-filter: blur(12px);
                display: none; align-items: center; justify-content: center;
                padding: 20px; opacity: 0; transition: opacity 0.3s ease;
            }
            .saree-lightbox-backdrop.open { display: flex; opacity: 1; }
            .lightbox-content {
                position: relative; max-width: 90vw; max-height: 90vh;
                display: flex; flex-direction: column; align-items: center;
            }
            .lightbox-content img {
                max-width: 100%; max-height: 78vh; object-fit: contain;
                border-radius: 12px; box-shadow: 0 25px 60px rgba(0,0,0,0.6);
                border: 1px solid rgba(191, 149, 63, 0.4);
            }
            .lightbox-close {
                position: absolute; top: -45px; right: 0;
                background: none; border: none; color: #fff; font-size: 2.2rem;
                cursor: pointer; width: 40px; height: 40px; display: grid; place-items: center;
            }
            .lightbox-caption {
                color: #C5B8AD; font-size: 0.82rem; margin-top: 14px; letter-spacing: 0.05em;
            }
        `;
        document.head.appendChild(style);

        // Event listeners
        const closeLb = () => lb.classList.remove("open");
        lb.querySelector(".lightbox-close").addEventListener("click", closeLb);
        lb.addEventListener("click", (e) => { if (e.target === lb) closeLb(); });

        document.addEventListener("click", (e) => {
            const img = e.target.closest("#activeGalleryImg, .mobile-main-img, .saree-thumb img");
            if (img && img.src) {
                const lbImg = document.getElementById("lightboxImg");
                lbImg.src = img.src;
                lb.classList.add("open");
            }
        });
    }
});

/* ==========================================================================
   FEATURE 2 & 3: FESTIVAL COUNTDOWN BANNER & QUICK CHECKOUT AUTOFILL
   ========================================================================== */
document.addEventListener("DOMContentLoaded", () => {
    // --- FEATURE 3: Festival / Wedding Season Countdown Banner ---
    if (!document.getElementById("festivalCountdownBanner")) {
        const banner = document.createElement("div");
        banner.id = "festivalCountdownBanner";
        banner.className = "festival-countdown-banner";
        banner.innerHTML = `
            <div class="countdown-content">
                <span>✨ <strong>Wedding & Festive Edit:</strong> Extra 10% off with code <strong>FESTIVE10</strong></span>
                <span id="countdownTimer" class="countdown-timer">Ends in 05h : 42m : 18s</span>
            </div>
        `;
        // Insert right at the top of the body
        document.body.insertBefore(banner, document.body.firstChild);

        // Styles
        const style = document.createElement("style");
        style.innerHTML = `
            .festival-countdown-banner {
                background: linear-gradient(90deg, #1A1714, #B49157, #1A1714);
                background-size: 200% auto;
                animation: gold-shimmer 6s linear infinite;
                color: #FAF9F6; text-align: center; padding: 8px 16px;
                font-size: 0.78rem; font-weight: 600; letter-spacing: 0.05em;
                position: relative; z-index: 100000;
                border-bottom: 1px solid rgba(180, 145, 87, 0.4);
            }
            .countdown-content {
                display: flex; justify-content: center; align-items: center; gap: 16px; flex-wrap: wrap;
            }
            .countdown-timer {
                background: rgba(255,255,255,0.15); padding: 2px 8px; border-radius: 4px;
                font-family: monospace; font-size: 0.8rem; color: #FCF6BA;
            }
            @keyframes gold-shimmer {
                to { background-position: 200% center; }
            }
        `;
        document.head.appendChild(style);

        // Countdown timer logic (rolls over 6 hours)
        let totalSeconds = 6 * 3600 + 42 * 60 + 18;
        setInterval(() => {
            if (totalSeconds > 0) totalSeconds--;
            const h = String(Math.floor(totalSeconds / 3600)).padStart(2, '0');
            const m = String(Math.floor((totalSeconds % 3600) / 60)).padStart(2, '0');
            const s = String(totalSeconds % 60).padStart(2, '0');
            const timerEl = document.getElementById("countdownTimer");
            if (timerEl) timerEl.textContent = `Ends in ${h}h : ${m}m : ${s}s`;
        }, 1000);
    }

    // --- FEATURE 2: Saved Addresses & Quick Autofill Enhancements ---
    const autofillBtn = document.createElement("button");
    autofillBtn.type = "button";
    autofillBtn.className = "btn btn-outline btn-small";
    autofillBtn.style.margin = "8px 0";
    autofillBtn.innerHTML = "⚡ Quick Autofill Last Address";
    
    // Find address forms on bag/checkout
    const addressBlock = document.querySelector(".address-book") || document.querySelector(".bag-aside");
    if (addressBlock && !document.getElementById("quickAutofillBtn")) {
        autofillBtn.id = "quickAutofillBtn";
        addressBlock.prepend(autofillBtn);

        autofillBtn.addEventListener("click", () => {
            const lastAddr = localStorage.getItem("dc_last_address") || localStorage.getItem("hs_last_address");
            if (lastAddr) {
                try {
                    const data = JSON.parse(lastAddr);
                    const nameInput = document.querySelector('[name="customer_name"]');
                    const phoneInput = document.querySelector('[name="phone"]');
                    const addrInput = document.querySelector('[name="address"]');
                    const pinInput = document.querySelector('[name="pincode"]');

                    if (nameInput && data.name) nameInput.value = data.name;
                    if (phoneInput && data.phone) phoneInput.value = data.phone;
                    if (addrInput && data.address) addrInput.value = data.address;
                    if (pinInput && data.pincode) pinInput.value = data.pincode;

                    if (window.HS && window.HS.toast) {
                        window.HS.toast("Address autofilled successfully!", "success");
                    }
                } catch(e) {
                    alert("No saved address found.");
                }
            } else {
                alert("No saved address found yet. Your address will be saved automatically upon your first order!");
            }
        });
    }
});

/* ==========================================================================
   FEATURE 3 (Abandoned Bag Welcome Back Modal) & 
   FEATURE 4 (WhatsApp Family Share with Custom Message)
   ========================================================================== */
document.addEventListener("DOMContentLoaded", () => {
    // --- FEATURE 3: Abandoned Bag / Welcome Back Reminder ---
    const cart = readJSON("hs_cart", []);
    if (cart.length > 0 && !sessionStorage.getItem("dc_welcome_shown")) {
        sessionStorage.setItem("dc_welcome_shown", "1");
        setTimeout(() => {
            const modal = document.createElement("div");
            modal.className = "drawer-backdrop open";
            modal.innerHTML = `
                <div class="drawer-panel" style="max-width:400px; height:auto; margin:auto; border-radius:16px; padding:24px; text-align:center;">
                    <h3 style="font-family:'Cormorant Garamond',serif; font-size:1.4rem; margin-bottom:8px;">✨ Still thinking about it?</h3>
                    <p style="font-size:0.86rem; color:var(--muted); margin-bottom:16px;">You have <strong>${cart.length} gorgeous saree(s)</strong> waiting in your bag. Free insured shipping is reserved for you today!</p>
                    <div style="display:grid; gap:10px;">
                        <a href="/bag" class="btn btn-primary" style="width:100%;">View My Bag & Checkout</a>
                        <button type="button" class="btn btn-outline btn-small" onclick="this.closest('.drawer-backdrop').remove()">Continue Browsing</button>
                    </div>
                </div>
            `;
            document.body.appendChild(modal);
        }, 3000);
    }

    // --- FEATURE 4: WhatsApp Family Share with Custom Message ---
    const pdpActions = document.querySelector(".pdp-actions") || document.querySelector(".mobile-bottom-bar");
    if (pdpActions && !document.getElementById("whatsappFamilyShareBtn")) {
        const shareBtn = document.createElement("button");
        shareBtn.type = "button";
        shareBtn.id = "whatsappFamilyShareBtn";
        shareBtn.className = "btn btn-outline";
        shareBtn.style.gridColumn = "1 / -1";
        shareBtn.style.borderColor = "#25D366";
        shareBtn.style.color = "#25D366";
        shareBtn.innerHTML = "💬 Ask Family on WhatsApp for Review";
        
        shareBtn.addEventListener("click", () => {
            const title = document.querySelector(".pdp-title, .mobile-title")?.textContent.trim() || "this saree";
            const price = document.querySelector(".pdp-price, .mobile-price-now")?.textContent.trim() || "";
            const customMsg = prompt("Add a custom message for your family/friends:", "Hey! What do you think of this gorgeous saree? Should I get it?");
            if (customMsg === null) return; // cancelled

            const text = `${customMsg}\n\n*${title}* - ${price}\nCheck it out here: ${window.location.href}`;
            window.open("https://wa.me/?text=" + encodeURIComponent(text), "_blank", "noopener");
        });

        pdpActions.appendChild(shareBtn);
    }
});

/* ==========================================================================
   FLOATING WHATSAPP CONCIERGE PILL
   ========================================================================== */
document.addEventListener("DOMContentLoaded", () => {
    if (!document.getElementById("floatingWhatsappConcierge")) {
        const pill = document.createElement("a");
        pill.id = "floatingWhatsappConcierge";
        pill.className = "floating-whatsapp-pill";
        pill.href = "https://wa.me/?text=" + encodeURIComponent("Hi Divya's Collection, I need help styling a saree for an upcoming occasion!");
        pill.target = "_blank";
        pill.rel = "noopener";
        pill.innerHTML = "💬 Live Styling Help";
        document.body.appendChild(pill);
    }
});
