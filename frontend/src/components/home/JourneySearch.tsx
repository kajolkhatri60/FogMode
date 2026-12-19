import { ArrowRight, CalendarDays, ChevronDown, MapPin, Search } from 'lucide-react';
import { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';

export function JourneySearch() {
  const navigate = useNavigate();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    navigate('/plan', { state: {
      from: String(form.get('from') ?? ''),
      to: String(form.get('to') ?? ''),
      date: String(form.get('date') ?? ''),
    } });
  };

  return (
    <section className="journey-search" id="journey-search" aria-labelledby="journey-search-title">
      <div className="journey-search__heading">
        <span className="section-eyebrow">START WITH YOUR JOURNEY</span>
        <h2 id="journey-search-title">Where are you travelling?</h2>
      </div>
      <form className="journey-search__form" onSubmit={submit}>
        <label className="search-field"><span>From (station code)</span><div><MapPin size={17} /><input name="from" defaultValue="AAA" placeholder="e.g. AAA" autoComplete="off" /></div></label>
        <span className="search-field__swap" aria-hidden="true"><ArrowRight size={17} /></span>
        <label className="search-field"><span>To (station code)</span><div><MapPin size={17} /><input name="to" defaultValue="BBB" placeholder="e.g. BBB" autoComplete="off" /></div></label>
        <label className="search-field search-field--interchange"><span>Interchange (optional)</span><div><ChevronDown size={17} /><select name="interchange" defaultValue="KYN"><option value="">Choose station</option><option value="KYN">Kalyan Junction (KYN)</option></select></div></label>
        <label className="search-field search-field--date"><span>Travel date</span><div><CalendarDays size={17} /><input name="date" type="date" defaultValue="2026-12-17" /></div></label>
        <button className="button button--primary journey-search__submit" type="submit"><Search size={17} /> Search connections</button>
      </form>
      <p className="journey-search__note">The AWS replay timetable demo uses synthetic data (AAA → KYN → BBB). It does not show real departures or ticket availability.</p>
    </section>
  );
}
