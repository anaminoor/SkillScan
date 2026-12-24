/* Starts the site: the shared shell, the router (the pages registered their routes), then the boot
   intro over the first page, once per page load. */
(function () {
  window.SS.shell.start();
  window.SS.router.start();
  window.SS.boot();
})();
