"use client";

import Image from "next/image";
import { ArrowLeft, ArrowRight, Eye, EyeOff, FileImage, Files, LogOut, MailPlus, ScanLine } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ApiError, api, Button, json, useClientReady } from "@/components/ui";
import { teams } from "@/teams";
import type { Team } from "@/types";

export function TeamBrand() {
  return <a className="team-brand" href="/" aria-label="ArtworkIQ team workspaces">
    <span className="brand-mark"><ScanLine size={21} aria-hidden="true" /></span><strong>ArtworkIQ</strong>
  </a>;
}

export function TeamSignOut({ team }: { team: Team }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function signOut() {
    setBusy(true);
    setError("");
    try {
      await api(`/api/auth/${team}/logout`, { method: "POST" });
      window.location.replace(teams[team].login);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign-out could not complete.");
      setBusy(false);
    }
  }
  return <div className="team-sign-out">
    <Button variant="ghost" size="small" onClick={() => void signOut()} disabled={busy}>
      <LogOut size={15} aria-hidden="true" />{busy ? "Signing out" : "Sign out"}
    </Button>
    {error && <p className="team-sign-out-error" role="alert">{error}</p>}
  </div>;
}

export function TeamLogin({ team, query = "", mode = "login" }: { team: Team; query?: string; mode?: "login" | "signup" }) {
  const info = teams[team];
  const Icon = team === "product" ? MailPlus : Files;
  const ready = useClientReady();
  const signup = mode === "signup";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const credentials = { username: values.get("username"), password: values.get("password") };
      const payload = signup ? { ...credentials, signup_code: values.get("signup_code") } : credentials;
      await api(`/api/auth/${team}/${mode}`, json(payload));
      window.location.replace(info.dashboard + query);
    } catch (reason) {
      setError(reason instanceof ApiError && reason.status === 404
        ? "Restart the ArtworkIQ backend to enable team account access."
        : reason instanceof Error ? reason.message : "The request could not complete.");
      setBusy(false);
    }
  }

  return <main className="team-login" aria-labelledby="team-login-heading">
    <section className="team-login-art" aria-label="Packaging artwork example">
      <TeamBrand />
      <figure className="team-art-sheet">
        <div className="team-art-grid">
          <Image src="/packaging-formats.webp" width={1120} height={1120}
            alt="Unbranded folding carton, stand-up pouch, and label roll" sizes="(max-width: 1100px) 40vw, 440px" priority />
        </div>
        <figcaption><FileImage size={15} aria-hidden="true" /> Cartons, pouches, and labels</figcaption>
      </figure>
    </section>
    <section className="team-login-body">
      <a className="team-back" href="/"><ArrowLeft size={16} aria-hidden="true" /> All workspaces</a>
      <div className="team-login-card">
        <span className="team-tile-icon"><Icon size={24} aria-hidden="true" /></span>
        <h1 id="team-login-heading"><span>{info.name}</span> {signup ? "sign-up" : "sign-in"}</h1>
        <p>{signup ? "Use the signup code from your workspace owner to create an account." : info.description}</p>
        <form className="team-login-form" method="post" onSubmit={submit} aria-busy={!ready || busy}>
          <fieldset className="workflow-form" disabled={!ready}>
            <div className="form-field">
              <label htmlFor="team-username">Username</label>
              <input id="team-username" name="username" autoComplete="username" autoCapitalize="none" spellCheck={false}
                defaultValue={signup ? "" : team} minLength={signup ? 3 : undefined} maxLength={100} required />
            </div>
            <div className="form-field">
              <label htmlFor="team-password">Password</label>
              <div className="team-password-control">
                <input id="team-password" name="password" type={showPassword ? "text" : "password"}
                  autoComplete={signup ? "new-password" : "current-password"} autoCapitalize="none" spellCheck={false}
                  minLength={signup ? 15 : undefined} maxLength={256}
                  aria-describedby={signup ? "team-password-help" : undefined} required />
                <Button variant="ghost" size="icon" aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-controls="team-password" disabled={busy} onClick={() => setShowPassword(!showPassword)}>
                  {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
                </Button>
              </div>
              {signup && <small id="team-password-help" className="team-field-help">Use at least 15 characters.</small>}
            </div>
            {signup && <div className="form-field">
              <label htmlFor="team-signup-code">Team signup code</label>
              <input id="team-signup-code" name="signup_code" type="password" autoComplete="off" maxLength={256} required />
            </div>}
            {error && <p className="banner banner-error" role="alert">{error}</p>}
            <Button variant="primary" type="submit" disabled={busy}>
              {signup ? (busy ? "Creating account" : "Sign up") : (busy ? "Signing in" : "Sign in")}
              <ArrowRight size={17} aria-hidden="true" />
            </Button>
          </fieldset>
        </form>
        <p className="team-account-link">
          {signup ? "Already have an account?" : "Need an account?"}{" "}
          <a href={(signup ? info.login : info.signup) + query}>{signup ? "Sign in" : "Sign up"}</a>
        </p>
      </div>
    </section>
  </main>;
}
