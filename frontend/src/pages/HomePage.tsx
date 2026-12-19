import { ArrowRight, Compass, Minus, Plus, Route, ShieldAlert, TrainFront } from 'lucide-react';
import { motion, useReducedMotion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { GlobeTrainScene } from '../components/hero/GlobeTrainScene';
import { JourneySearch } from '../components/home/JourneySearch';

export function HomePage() {
  const reduceMotion = useReducedMotion();

  return (
    <div className="home-page">
      <section className="hero" aria-labelledby="hero-title">
        <motion.div
          className="hero__copy"
          initial={reduceMotion ? false : { opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, ease: 'easeOut' }}
        >
          <h1 id="hero-title">
            Know before you miss
            <br />
            your connection.
          </h1>
          <p className="hero__description">
            Predict connection risk across live Indian rail transfers, navigate complex stations in 3D, and review feasible Plan B routes early.
          </p>
          <div className="hero__actions">
            <Link className="button button--primary" to="/plan">
              <span>Plan a journey</span>
              <ArrowRight size={15} strokeWidth={2.2} />
            </Link>
            <Link className="button button--outline" to="/active">
              Track existing journey
            </Link>
          </div>
        </motion.div>

        <motion.div
          className="hero__visual"
          initial={reduceMotion ? false : { opacity: 0, scale: 0.97 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.65, delay: 0.08, ease: 'easeOut' }}
        >
          <GlobeTrainScene reduceMotion={Boolean(reduceMotion)} />
        </motion.div>
      </section>

      <section className="visual-cards" aria-label="Core capabilities">
        {/* Card 1: Predict connection risk */}
        <motion.div
          initial={reduceMotion ? false : { opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, delay: 0.12 }}
        >
          <Link to="/active" className="visual-card">
            <img
              src="/images/card-predict.jpg"
              alt="Modern high-speed passenger train arriving at a sunlit station platform"
              className="visual-card__img"
            />
            <div className="visual-card__scrim visual-card__scrim--strong" />

            <span className="visual-card__badge" aria-hidden="true">
              <ShieldAlert size={20} strokeWidth={1.9} />
            </span>

            <div className="visual-card__content">
              <h2 className="visual-card__title">Predict connection risk</h2>

              <div className="risk-timeline" aria-label="Sample transfer timeline: Arrives 10:24, Buffer 18 min, Departs 10:42">
                <div className="risk-timeline__times">
                  <div className="risk-timeline__stop">
                    <span>Arrives</span>
                    <strong>10:24</strong>
                  </div>
                  <div className="risk-timeline__stop risk-timeline__stop--right">
                    <span>Departs</span>
                    <strong>10:42</strong>
                  </div>
                </div>
                <div className="risk-timeline__track">
                  <span className="risk-timeline__dot risk-timeline__dot--active" />
                  <span className="risk-timeline__line" />
                  <span className="risk-timeline__pill">Buffer 18 min</span>
                  <span className="risk-timeline__line" />
                  <span className="risk-timeline__dot" />
                </div>
              </div>
            </div>
          </Link>
        </motion.div>

        {/* Card 2: Navigate in 3D */}
        <motion.div
          initial={reduceMotion ? false : { opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, delay: 0.2 }}
        >
          <Link to="/stations" className="visual-card">
            <img
              src="/images/card-navigate.jpg"
              alt="Bright vaulted glass train station concourse with travelers walking"
              className="visual-card__img"
            />
            <div className="visual-card__scrim" />

            <span className="visual-card__badge" aria-hidden="true">
              <TrainFront size={20} strokeWidth={1.9} />
            </span>

            <div className="visual-card__content">
              <h2 className="visual-card__title">Navigate in 3D</h2>
            </div>
          </Link>
        </motion.div>

        {/* Card 3: Find your Plan B */}
        <motion.div
          initial={reduceMotion ? false : { opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, delay: 0.28 }}
        >
          <Link to="/rescue" className="visual-card">
            <img
              src="/images/card-planb.jpg"
              alt="Aerial satellite map with glowing blue alternative railway route"
              className="visual-card__img"
            />
            <div className="visual-card__scrim visual-card__scrim--map" />

            <span className="visual-card__badge" aria-hidden="true">
              <Route size={20} strokeWidth={1.9} />
            </span>

            <div className="map-controls" aria-hidden="true">
              <span className="map-controls__btn"><Plus size={12} strokeWidth={2.4} /></span>
              <span className="map-controls__divider" />
              <span className="map-controls__btn"><Minus size={12} strokeWidth={2.4} /></span>
            </div>

            <span className="map-locate" aria-hidden="true">
              <Compass size={13} strokeWidth={2.2} />
            </span>

            <div className="visual-card__content">
              <h2 className="visual-card__title">Find your Plan B</h2>
            </div>
          </Link>
        </motion.div>
      </section>

      <JourneySearch />

      <footer className="home-footer">
        <span>FogMode · Connection guard for Indian Railways</span>
        <span>Data freshness is always labeled across live, cached, timetable, and demo states.</span>
      </footer>
    </div>
  );
}