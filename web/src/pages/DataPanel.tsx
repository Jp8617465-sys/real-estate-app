export function DataPanel() {
  return (
    <section className="panel">
      <h2>Your data</h2>
      <p className="muted small">
        Everything this agency holds, as one file you can keep and check. It changes nothing in the workspace. While this is a prototype it holds synthetic material only; real client data is allowed only once James decides, and must be stored in Australia.
      </p>
      <p>
        <a className="button primary" href="/api/v1/export" download>Download an export</a>
      </p>
      <p className="muted small">To practise a restore, see docs/ops/backup-and-restore.md.</p>
    </section>
  );
}
