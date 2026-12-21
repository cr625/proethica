/*
 * Synthesis view behaviors, shared by the validation-study case evaluation
 * interface and the Step-4 review tabs. Initializes the popovers and collapse
 * chevrons used by the shared view partials (app/templates/shared/synthviews/).
 *
 * Idempotent and scope-agnostic: it initializes any not-yet-initialized
 * popover/toggle inside an element carrying the `.synthview` class, so it works
 * whether the views are all on one page (study) or inside Bootstrap tab panes
 * (Step-4 review). Safe to call multiple times.
 */
(function () {
  // Only the reader supplies these lists. Leave the plain-text study
  // popovers and the generated questions alone.
  function linkList(el) {
    if (!el.matches('#questions .qc-board-question .qc-conclusion:not(.qc-conclusion-analytical) .qc-resolution-chip')) return;
    var templates = el.closest('#questions').querySelectorAll('template[data-qc-title]');
    return Array.from(templates).find(function (t) {
      return t.dataset.qcTitle === el.dataset.bsTitle && t.dataset.qcContent === el.dataset.bsContent;
    });
  }

  var openList;
  function attachLinkList(el, template) {
    // Append the tip directly after its trigger, keeping links in tab order.
    var wrapper = document.createElement('span');
    el.before(wrapper);
    wrapper.append(el);
    el.setAttribute('role', 'button');
    el.setAttribute('aria-expanded', 'false');
    var popover = new bootstrap.Popover(el, {
      container: wrapper,
      trigger: 'manual',
      animation: false,
      placement: 'auto',
      html: true,
      customClass: 'qc-link-popover',
      content: function () { return template.content.firstElementChild.cloneNode(true); }
    });
    var timer;
    function hide() {
      clearTimeout(timer);
      if (openList === hide) openList = null;
      popover.hide();
      el.setAttribute('aria-expanded', 'false');
    }
    function show() {
      clearTimeout(timer);
      if (openList === hide) return;
      if (openList) openList();
      openList = hide;
      popover.show();
      el.setAttribute('aria-expanded', 'true');
    }
    // A tap can emit mouseleave while focus is still on the badge. Keep
    // the list open through that event and while tabbing between its links.
    wrapper.addEventListener('mouseenter', show);
    wrapper.addEventListener('focusin', show);
    el.addEventListener('click', show);
    wrapper.addEventListener('mouseleave', function () {
      if (!wrapper.contains(document.activeElement)) timer = setTimeout(hide, 250);
    });
    wrapper.addEventListener('focusout', function (ev) {
      if (!wrapper.contains(ev.relatedTarget)) hide();
    });
    wrapper.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') {
        el.focus();
        hide();
      } else if (ev.target === el && ['Enter', ' ', 'ArrowDown'].includes(ev.key)) {
        ev.preventDefault();
        show();
        var first = wrapper.querySelector('a');
        if (first) first.focus();
      }
    });
  }

  function initSynthViews(root) {
    root = root || document;
    if (typeof bootstrap === 'undefined' || !bootstrap.Popover) {
      return;
    }
    // Popovers: character mentions, provision-code badges, role badges,
    // provision type chips, secondary-conclusion chips, resolution-pattern
    // chips. Skip any element already initialized.
    var popoverSelectors = [
      '.char-mention[data-bs-toggle="popover"]',
      '.provision-badge[data-bs-toggle="popover"]',
      '.role-badge[data-bs-toggle="popover"]',
      '.provision-type-chip[data-bs-toggle="popover"]',
      '.qc-secondary-chip[data-bs-toggle="popover"]',
      '.qc-resolution-chip[data-bs-toggle="popover"]',
      '.tl-grounding-chip[data-bs-toggle="popover"]'
    ];
    // Shared keep-open plumbing (ontology-popovers.js, loaded before this
    // script on both consumer pages): popovers stay open while the pointer
    // is inside the tip, so the ontology links (Q&C provisions, timeline
    // grounding) are clickable on hover.
    root.querySelectorAll(popoverSelectors.join(',')).forEach(function (el) {
      if (!bootstrap.Popover.getInstance(el)) {
        var template = linkList(el);
        if (template) attachLinkList(el, template);
        else attachKeepOpenPopover(el);
      }
    });

    // A popover-anchored link nested inside a collapse-toggle row must not also
    // fire the parent's collapse handler. Bind once at window capture phase.
    if (!window.__synthviewClickGuard) {
      window.__synthviewClickGuard = true;
      window.addEventListener('click', function (e) {
        if (e.target && e.target.closest && e.target.closest('.char-mention')) {
          e.stopPropagation();
          e.stopImmediatePropagation();
        }
      }, true);
    }
  }

  window.initSynthViews = initSynthViews;
  document.addEventListener('DOMContentLoaded', function () {
    initSynthViews(document);
  });
})();
