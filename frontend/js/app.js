/* Wires the two screens together: the upload form, then the results of its analysis. */
(function () {
  const { clear, buildUpload, buildDashboard } = window.SS;
  const upload = document.getElementById("screen-upload");
  const dash = document.getElementById("screen-dash");

  function showUpload() {
    clear(dash);
    dash.classList.add("hidden");
    upload.classList.remove("hidden");
    clear(upload);
    buildUpload(upload, showResults);
  }

  /** how: { live, jdSent } */
  function showResults(data, how) {
    upload.classList.add("hidden");
    dash.classList.remove("hidden");
    buildDashboard(dash, data, showUpload, how);
    window.scrollTo(0, 0);
  }

  showUpload();
})();
