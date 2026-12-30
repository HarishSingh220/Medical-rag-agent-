import { useState, type FormEvent } from "react";
import { ArrowRight, BookOpenCheck, Eye, EyeOff, FileSearch, LockKeyhole, Microscope, ShieldCheck, Sparkles, Stethoscope } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { useAuth } from "../AuthContext";

interface AuthPageProps {
  mode: "login" | "signup";
  onModeChange?: (mode: "login" | "signup") => void;
}

export function AuthPage({ mode, onModeChange }: AuthPageProps) {
  const navigate = useNavigate();
  const { signIn, signUp } = useAuth();
  const isSignup = mode === "signup";
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (isSignup && password !== confirmPassword) {
      setError("Your passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      if (isSignup) await signUp(fullName, email, password);
      else await signIn(email, password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const switchMode = (next: "login" | "signup") => {
    onModeChange?.(next);
    navigate(next === "signup" ? "/signup" : "/login");
  };

  return (
    <main className="auth-shell">
      <section className="auth-story">
        <div className="auth-story-grid" />
        <div className="auth-story-glow auth-story-glow-one" />
        <div className="auth-story-glow auth-story-glow-two" />
        <div className="auth-story-content">
          <Link to="/login" className="brand-lockup auth-brand">
            <span className="brand-symbol"><Stethoscope size={20} strokeWidth={2.2} /></span>
            <span>medassist<span className="brand-light"> research</span></span>
          </Link>

          <div className="story-copy">
            <div className="eyebrow eyebrow-dark"><Sparkles size={13} /> EVIDENCE, CONNECTED</div>
            <h1>Good research<br />starts with <em>better questions.</em></h1>
            <p>Bring your medical literature together. Explore papers, understand documents and follow the evidence — all in one focused workspace.</p>
          </div>

          <div className="story-visual" aria-hidden="true">
            <div className="visual-orbit orbit-one" />
            <div className="visual-orbit orbit-two" />
            <div className="visual-core"><Stethoscope size={34} /></div>
            <div className="visual-card visual-card-top">
              <span className="visual-card-icon"><BookOpenCheck size={16} /></span>
              <span><strong>Research library</strong><small>Documents, connected</small></span>
              <span className="visual-dot" />
            </div>
            <div className="visual-card visual-card-bottom">
              <span className="visual-card-icon mint"><ShieldCheck size={16} /></span>
              <span><strong>Evidence first</strong><small>Sources stay in view</small></span>
              <span className="visual-check">✓</span>
            </div>
          </div>

          <div className="auth-feature-row">
            <div><FileSearch size={17} /><span>Search biomedical literature</span></div>
            <div><Microscope size={17} /><span>Understand research papers</span></div>
            <div><LockKeyhole size={17} /><span>Private workspaces</span></div>
          </div>
          <div className="auth-story-footer">
            <span>Built for curious minds and careful research.</span>
            <span>EDUCATIONAL RESEARCH TOOL</span>
          </div>
        </div>
      </section>

      <section className="auth-panel">
        <div className="auth-panel-top">
          <span className="mobile-brand"><span className="brand-symbol"><Stethoscope size={18} /></span> medassist research</span>
          <div className="secure-note"><span className="secure-dot" /> PRIVATE RESEARCH SPACE</div>
        </div>

        <div className="auth-form-wrap">
          <div className="auth-heading">
            <div className="auth-heading-icon"><Stethoscope size={20} /></div>
            <div className="eyebrow">YOUR RESEARCH WORKSPACE</div>
            <h2>{isSignup ? "Create your account" : "Welcome back"}</h2>
            <p>{isSignup ? "Set up your private space for medical literature and document research." : "Sign in to pick up where your research left off."}</p>
          </div>

          <form className="auth-form" onSubmit={handleSubmit}>
            {isSignup && (
              <label className="field-label">
                Full name
                <input
                  autoComplete="name"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="Your name"
                  required
                  maxLength={100}
                />
              </label>
            )}
            <label className="field-label">
              Email address
              <input
                type="email"
                autoComplete="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="name@example.com"
                required
              />
            </label>
            <label className="field-label">
              <span className="label-line"><span>Password</span>{isSignup && <span className="field-hint">10+ characters · letters and numbers</span>}</span>
              <span className="password-field">
                <input
                  type={showPassword ? "text" : "password"}
                  autoComplete={isSignup ? "new-password" : "current-password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder={isSignup ? "Create a strong password" : "Enter your password"}
                  required
                  minLength={isSignup ? 10 : 1}
                  maxLength={128}
                />
                <button type="button" className="password-toggle" onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? "Hide password" : "Show password"}>
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </span>
            </label>
            {isSignup && (
              <label className="field-label">
                Confirm password
                <input
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  placeholder="Enter your password again"
                  required
                  minLength={10}
                  maxLength={128}
                />
              </label>
            )}

            {error && <div className="form-error" role="alert">{error}</div>}

            {!isSignup && <div className="form-helper"><span>Protected session</span><span>12-hour sign-in</span></div>}

            <button className="primary-button auth-submit" type="submit" disabled={busy}>
              {busy ? <span className="spinner" /> : <>{isSignup ? "Create account" : "Sign in"} <ArrowRight size={17} /></>}
            </button>
          </form>

          <div className="auth-switch">
            {isSignup ? "Already have an account?" : "New to MedAssist?"}
            <button type="button" onClick={() => switchMode(isSignup ? "login" : "signup")}>
              {isSignup ? "Sign in" : "Create an account"}
            </button>
          </div>

          <div className="auth-security-note">
            <ShieldCheck size={16} />
            <span>Your session uses a secure, HTTP-only cookie. Your password is never stored in plain text.</span>
          </div>
          <p className="auth-disclaimer">MedAssist Research is an educational research assistant, not a medical device. It does not provide diagnosis or treatment.</p>
        </div>

        <div className="auth-panel-footer">
          <span>© 2026 MedAssist Research</span>
          <span><LockKeyhole size={12} /> Secure access</span>
        </div>
      </section>
    </main>
  );
}
