import { ArrowRight, Clock3, ShieldAlert, X } from 'lucide-react';
import { RefObject } from 'react';
import './demo-dialog.css';

export function DemoDialog({ dialogRef }: { dialogRef: RefObject<HTMLDialogElement | null> }) {
  return (
    <dialog ref={dialogRef} className="demo-dialog" aria-labelledby="demo-title" onClick={(event) => {
      if (event.target === event.currentTarget) event.currentTarget.close();
    }}>
      <div className="demo-dialog__header">
        <span className="demo-dialog__badge"><span /> SIMULATED DEMO</span>
        <button className="demo-dialog__close" type="button" aria-label="Close demo" onClick={() => dialogRef.current?.close()}><X size={18} /></button>
      </div>
      <h2 id="demo-title">See how FogMode thinks ahead</h2>
      <p className="demo-dialog__intro">A sample two-train journey shows how a delay can change the transfer decision.</p>
      <div className="demo-dialog__trip">
        <div className="demo-dialog__leg"><span className="demo-dialog__station-dot" /><div><strong>Inbound train</strong><span>Arriving at interchange</span></div><b>+18 min</b></div>
        <div className="demo-dialog__connector"><span /></div>
        <div className="demo-dialog__leg"><span className="demo-dialog__station-dot demo-dialog__station-dot--brass" /><div><strong>Transfer window</strong><span>Estimated time available</span></div><b>12 min</b></div>
        <div className="demo-dialog__connector"><span /></div>
        <div className="demo-dialog__leg"><span className="demo-dialog__station-dot demo-dialog__station-dot--outline" /><div><strong>Next departure</strong><span>Sample timetable scenario</span></div><b>12:46</b></div>
      </div>
      <div className="demo-dialog__assessment"><ShieldAlert size={19} /><p><strong>Connection at risk</strong><span>The sample transfer estimate is longer than the available time. FogMode would explain the evidence and show feasible alternatives.</span></p></div>
      <div className="demo-dialog__meta"><Clock3 size={14} /> Demo scenario · Not live train data</div>
      <button className="button button--primary demo-dialog__action" type="button" onClick={() => dialogRef.current?.close()}>Got it <ArrowRight size={16} /></button>
    </dialog>
  );
}
