"use client";
export default function ErrorPage() {
  return <main className="shell"><section className="entry"><h1>Couldn’t load this whisky.</h1><p role="alert">Please try again later.</p><button className="action-button" onClick={()=>window.location.reload()}>Try again</button><a className="retry" href="/">Back home</a></section></main>;
}
