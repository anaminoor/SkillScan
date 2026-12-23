/* 404: any route the router does not know. */
(function () {
  const { el, router } = window.SS;

  function render(root, params) {
    root.append(el("section", { class: "page empty-state notfound" }, [
      el("div", { class: "panel log" }, [
        el("div", { class: "line step done", text: `$ open ${params.path}` }),
        el("div", { class: "line err", text: "✗ [ 404 ] route not found" }),
      ]),
      el("h1", { text: "Nothing on this frequency" }),
      el("p", { class: "lede", text: "That page does not exist. Head home, or start a scan." }),
      el("div", { class: "buttons" }, [
        el("a", { class: "btn", href: "#/", text: "Home" }),
        el("a", { class: "btn ghost", href: "#/scan", text: "Start scan" }),
      ]),
    ]));
  }

  router.fallback({ title: "Not found", render });
})();
