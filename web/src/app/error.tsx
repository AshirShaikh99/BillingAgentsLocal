"use client";

export default function WorkspaceError({ reset }: { reset: () => void }) {
  return (
    <main role="alert" style={{ padding: "2rem" }}>
      <h1>The workspace interface encountered an error</h1>
      <p>
        Retry the interface. If the problem persists, restart the local
        application.
      </p>
      <button onClick={reset}>Try again</button>
    </main>
  );
}
