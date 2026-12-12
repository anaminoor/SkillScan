/* The one place an analysis result lives, shared by every page: in memory only.
   Never written to localStorage, sessionStorage, cookies or the URL; a reload forgets it. */
(function () {
  const state = {
    result: null,   // the API's result: matches (your pasted job first, then by score), resume_skills, ...
    live: true,     // false while the sample data is shown
    jdSent: false,  // a job description was pasted for this result
    decisions: {},  // accepted / rejected bullet rewrites, "job_id:index" -> "accepted" | "rejected"
  };
  const listeners = new Set();

  function emit() { for (const fn of listeners) fn(state); }

  const store = {
    get result() { return state.result; },
    get live() { return state.live; },
    get jdSent() { return state.jdSent; },
    get decisions() { return state.decisions; },
    /** how: { live, jdSent } */
    setResult(result, how) {
      state.result = result;
      state.live = how.live;
      state.jdSent = Boolean(how.jdSent);
      state.decisions = {};
      emit();
    },
    match(id) {
      return state.result ? state.result.matches.find((m) => m.job_id === id) || null : null;
    },
    /** Calls fn(state) now and on every change; returns a function that stops it. */
    subscribe(fn) {
      listeners.add(fn);
      fn(state);
      return () => listeners.delete(fn);
    },
  };

  window.SS = Object.assign(window.SS || {}, { store });
})();
