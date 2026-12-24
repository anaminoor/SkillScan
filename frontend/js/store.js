/* The latest result, in memory only: the analysis, how it was made and the bullet choices.
   Never written to localStorage, sessionStorage, IndexedDB or cookies, so it is gone when the
   tab closes or reloads. */
(function () {
  // { data, how: { live, jdSent }, decisions: { "jobId:i": "accepted" | "rejected" },
  //   tailored: { jobId: [bullet suggestions] } }
  let state = null;
  const listeners = new Set();

  function notify() { listeners.forEach((fn) => fn(state)); }

  const store = {
    /** The result, or null when no scan has run in this page. */
    get() { return state; },
    set(data, how) {
      state = { data, how: { live: true, jdSent: false, ...how }, decisions: {}, tailored: {} };
      notify();
    },
    clear() {
      state = null;
      notify();
    },
    /** fn(state) on every change; returns a function that stops listening. */
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    /** A job's bullets: tailored by POST /api/rewrite if that has been done, else as the scan gave them. */
    bulletsOf(m) {
      return (state && state.tailored[m.job_id]) || m.bullets;
    },
    /** Keep a job's tailored bullets, if `forState` is still the current result (not an older scan's). */
    setTailored(forState, jobId, bullets) {
      if (state !== forState) return false;
      state.tailored[jobId] = bullets;
      return true;
    },
    /** The match with this job id, its index in rank order, or null. */
    find(jobId) {
      if (!state) return null;
      const i = state.data.matches.findIndex((m) => m.job_id === jobId);
      return i < 0 ? null : { match: state.data.matches[i], index: i };
    },
  };

  window.SS = Object.assign(window.SS || {}, { store });
})();
