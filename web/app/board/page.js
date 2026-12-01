"use client";

import { useEffect, useState } from "react";
import Shell from "../../components/Shell";
import { apiJson } from "../../lib/api";
import { money, tradeLabel } from "../../lib/format";

const COLUMNS = [
  ["hold", "On hold"],
  ["estimating", "Estimating"],
  ["ready", "Ready"],
  ["sent", "Out for signature"],
  ["signed", "Signed"],
];

export default function BoardPage() {
  const [me, setMe] = useState(null);
  const [jobs, setJobs] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([apiJson("/api/auth/me"), apiJson("/api/projects")])
      .then(([user, projects]) => {
        setMe(user);
        setJobs(projects);
      })
      .catch((err) => setError(err.message));
  }, []);

  const counts = {
    jobs: jobs ? jobs.length : 0,
    ready: jobs ? jobs.filter((job) => job.column === "ready" || job.column === "sent").length : 0,
    signed: jobs ? jobs.filter((job) => job.column === "signed").length : 0,
    hold: jobs ? jobs.filter((job) => job.column === "hold").length : 0,
  };

  return (
    <Shell company={me ? me.company.name : ""}>
      <div data-testid="board">
        <div className="page-head">
          <div>
            <p className="kicker">Job board</p>
            <h1>{me ? me.company.name : "Jobs"}</h1>
          </div>
          <a className="btn" href="/projects/new" data-testid="new-project">New project</a>
        </div>
        {error ? <p className="error">{error}</p> : null}
        <div className="stats">
          <div className="stat"><b>{counts.jobs}</b><span>Projects</span></div>
          <div className="stat"><b>{counts.ready}</b><span>Ready or out</span></div>
          <div className="stat"><b>{counts.signed}</b><span>Signed</span></div>
          <div className="stat"><b>{counts.hold}</b><span>Held by a failing check</span></div>
        </div>
        <div className="board">
          {COLUMNS.map(([key, label]) => (
            <section className="col" key={key}>
              <h2>{label}</h2>
              {(jobs || []).filter((job) => job.column === key).map((job) => (
                <a className="job" key={job.id} href={`/projects/${job.id}`} data-testid={`job-${job.trade}-${job.id}`}>
                  <span className="chip">{tradeLabel(job.trade)}</span>
                  {job.fail_count ? <span className="chip fail">{job.fail_count} fail</span> : null}
                  {job.flag_count ? <span className="chip flag">{job.flag_count} flag</span> : null}
                  <strong>{job.name}</strong>
                  <div className="sub">{job.client}</div>
                  <div className="sub">{job.address}</div>
                  <div className="total">{money(job.client_total)}</div>
                </a>
              ))}
            </section>
          ))}
        </div>
        <div className="table-wrap card">
          <table>
            <thead>
              <tr>
                <th>Project</th>
                <th>Trade</th>
                <th>Client</th>
                <th>Status</th>
                <th className="num">Client total</th>
              </tr>
            </thead>
            <tbody>
              {(jobs || []).map((job) => (
                <tr key={job.id}>
                  <td><a href={`/projects/${job.id}`}>{job.name}</a></td>
                  <td>{tradeLabel(job.trade)}</td>
                  <td>{job.client}</td>
                  <td>{job.column}</td>
                  <td className="num">{money(job.client_total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Shell>
  );
}
