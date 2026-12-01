"use client";

import { clearToken } from "../lib/api";

export default function Shell({ company, children }) {
  return (
    <div className="shell">
      <aside className="rail">
        <a className="mark" href="/board">
          <span className="mark-badge">RD</span>
          <span>
            <strong>Rebuilt Designer</strong>
            <em>Plans and quotes</em>
          </span>
        </a>
        <nav>
          <a href="/board">Jobs</a>
          <a href="/projects/new">New project</a>
          <a href="/company">Company</a>
        </nav>
        <div className="rail-foot">
          {company ? <p className="rail-co">{company}</p> : null}
          <button
            type="button"
            onClick={() => {
              clearToken();
              window.location.href = "/login";
            }}
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}
