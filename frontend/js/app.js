/* Wires the two screens together and keeps the header badge honest: LIVE for real analyses,
   MOCK DATA while the sample results are on screen. */
(function () {
  const { clear, buildUpload, buildDashboard } = window.SS;
  const upload = document.getElementById("screen-upload");
  const dash = document.getElementById("screen-dash");
  const status = document.querySelector(".top .status");
  const mode = document.getElementById("mode");

  function setMode(live) {
    mode.textContent = live ? "LIVE" : "MOCK DATA";
    status.classList.toggle("mock", !live);
  }

  function showUpload() {
    setMode(true);
    clear(dash);
    dash.classList.add("hidden");
    upload.classList.remove("hidden");
    clear(upload);
    buildUpload(upload, showResults);
  }

  /** how: { live, jdSent } */
  function showResults(data, how) {
    setMode(how.live);
    upload.classList.add("hidden");
    dash.classList.remove("hidden");
    buildDashboard(dash, data, showUpload, how);
    window.scrollTo(0, 0);
  }

  showUpload();
})();
