import { ArrowLeft, Construction } from 'lucide-react';
import { Link } from 'react-router-dom';

export function ComingSoonPage({ title }: { title: string }) {
  return (
    <section className="coming-soon">
      <span className="coming-soon__icon"><Construction size={25} /></span>
      <p className="section-eyebrow">FOGMODE · IN PROGRESS</p>
      <h1>{title}</h1>
      <p>This page is being built in sequence. The homepage and its navigation are ready for the next screen.</p>
      <Link className="button button--primary" to="/"><ArrowLeft size={16} /> Back to home</Link>
    </section>
  );
}
