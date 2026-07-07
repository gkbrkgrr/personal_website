// Mobile navbar toggle
(function () {
  var toggle = document.querySelector('.navbar__toggle');
  var navbar = document.querySelector('.navbar');
  if (toggle && navbar) {
    toggle.addEventListener('click', function () {
      var expanded = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', !expanded);
      navbar.classList.toggle('navbar--open');
    });
  }
})();

// Highlight the active navigation link
(function () {
  var currentPath = window.location.pathname;
  if (currentPath !== "/") currentPath = currentPath.replace(/\/$/, "");
  document.querySelectorAll(".navbar__links a").forEach(function (link) {
    var href = link.getAttribute("href") || "";
    if (href === currentPath || (currentPath === "/" && href === "/")) {
      link.classList.add("active");
    }
  });
})();

// Keyboard support for copy-to-clipboard
(function () {
  var copyEl = document.querySelector(".about__link--copy");
  if (copyEl) {
    copyEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        copyEl.click();
      }
    });
  }
})();
