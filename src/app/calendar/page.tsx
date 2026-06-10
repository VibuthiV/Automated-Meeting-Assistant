import React from "react";
import fs from "fs";
import path from "path";
import {
  CalendarBlank,
  CheckCircle,
  Warning,
  Key,
  ShieldCheck,
  Compass
} from "@phosphor-icons/react/dist/ssr";

// Apple Style Card Container
interface BentoCardProps {
  children: React.ReactNode;
  className?: string;
}

function BentoCard({ children, className = "" }: BentoCardProps) {
  return (
    <div className={`bg-white border border-[#e0e0e0] rounded-[18px] p-6 md:p-8 flex flex-col gap-6 h-full ${className}`}>
      {children}
    </div>
  );
}

export default function CalendarSync() {
  const credentialsPath = path.join(process.cwd(), "credentials.json");
  const tokenPath = path.join(process.cwd(), "session", "calendar_token.json");

  const hasCredentials = fs.existsSync(credentialsPath);
  const hasToken = fs.existsSync(tokenPath);

  const steps = [
    {
      title: "Enable Google Calendar API",
      desc: "Go to Google Cloud Console, select your project, and search for and enable 'Google Calendar API'."
    },
    {
      title: "Create Desktop OAuth Credentials",
      desc: "Navigate to Credentials → Create Credentials → OAuth client ID. Select application type 'Desktop App' and create."
    },
    {
      title: "Download Credentials File",
      desc: "Download the client ID credentials JSON, rename it to 'credentials.json', and save it in the root folder of this project."
    },
    {
      title: "Run First Extraction",
      desc: "During the first meeting extraction run, a local browser tab will open requesting OAuth verification. Login and authorize. The token will save to session/calendar_token.json, avoiding further login prompts."
    }
  ];

  return (
    <div className="py-20 md:py-24 px-6 md:px-12 lg:px-16 flex flex-col gap-10 bg-white min-h-screen max-w-6xl mx-auto">
      {/* ── Page Title ────────────────────────────────────────── */}
      <div className="flex flex-col gap-2">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-[11px] bg-[#f5f5f7] border border-[#e0e0e0] flex items-center justify-center text-[#0066cc]">
            <CalendarBlank size={18} weight="fill" />
          </div>
          <h1 className="text-[28px] md:text-[34px] font-semibold tracking-tight text-[#1d1d1f] font-display">Calendar Integration</h1>
        </div>
        <p className="text-[17px] leading-[1.47] text-[#7a7a7a] max-w-xl mt-1">
          Automate deadline synchronization by linking your Google Calendar account. The bot pushes meeting task dates straight to your primary agenda.
        </p>
      </div>

      {/* ── Integration Status Cards ──────────────────────────── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6 w-full">
        
        {/* Credentials Status */}
        <BentoCard>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-[11px] bg-[#f5f5f7] border border-[#e0e0e0] flex items-center justify-center text-[#1d1d1f]">
                <Key size={20} />
              </div>
              <div>
                <span className="text-[11px] font-semibold text-[#7a7a7a] uppercase tracking-wider block">OAuth Client</span>
                <span className="text-[15px] font-semibold text-[#1d1d1f] mt-0.5 block font-display">credentials.json</span>
              </div>
            </div>
            {hasCredentials ? (
              <span className="flex items-center gap-1.5 px-3 py-1 bg-[#16a34a]/5 text-[#16a34a] rounded-full text-[11px] font-semibold border border-[#16a34a]/20">
                <CheckCircle size={12} weight="bold" />
                <span>Found</span>
              </span>
            ) : (
              <span className="flex items-center gap-1.5 px-3 py-1 bg-[#d97706]/5 text-[#d97706] rounded-full text-[11px] font-semibold border border-[#d97706]/20">
                <Warning size={12} weight="bold" />
                <span>Missing</span>
              </span>
            )}
          </div>
          <p className="text-[13px] text-[#7a7a7a] leading-relaxed">
            The OAuth secrets file allows the backend scripts to authenticate with Google APIs.
          </p>
        </BentoCard>

        {/* Token status */}
        <BentoCard>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-[11px] bg-[#f5f5f7] border border-[#e0e0e0] flex items-center justify-center text-[#1d1d1f]">
                <ShieldCheck size={20} />
              </div>
              <div>
                <span className="text-[11px] font-semibold text-[#7a7a7a] uppercase tracking-wider block">Access Token</span>
                <span className="text-[15px] font-semibold text-[#1d1d1f] mt-0.5 block font-display">calendar_token.json</span>
              </div>
            </div>
            {hasToken ? (
              <span className="flex items-center gap-1.5 px-3 py-1 bg-[#16a34a]/5 text-[#16a34a] rounded-full text-[11px] font-semibold border border-[#16a34a]/20">
                <CheckCircle size={12} weight="bold" />
                <span>Authorized</span>
              </span>
            ) : (
              <span className="flex items-center gap-1.5 px-3 py-1 bg-[#f5f5f7] text-[#7a7a7a] rounded-full text-[11px] font-semibold border border-[#e0e0e0]">
                <span>Pending</span>
              </span>
            )}
          </div>
          <p className="text-[13px] text-[#7a7a7a] leading-relaxed">
            Once authorized, Google Calendar tokens are securely cached locally on disk.
          </p>
        </BentoCard>
      </div>

      {/* ── Setup instructions ────────────────────────────────── */}
      <BentoCard>
        <div className="flex items-center gap-2.5 border-b border-[#e0e0e0] pb-3">
          <Compass size={18} className="text-[#0066cc]" />
          <h3 className="text-[17px] font-semibold text-[#1d1d1f] font-display">Setup Instructions Guide</h3>
        </div>

        <div className="flex flex-col gap-6 mt-2">
          {steps.map((step, idx) => (
            <div key={idx} className="flex gap-4 items-start">
              <div className="w-7 h-7 rounded-full bg-[#f5f5f7] border border-[#e0e0e0] flex items-center justify-center text-[13px] font-semibold text-[#1d1d1f] shrink-0 font-display">
                {idx + 1}
              </div>
              <div className="flex flex-col gap-1">
                <span className="text-[15px] font-semibold text-[#1d1d1f] font-display">{step.title}</span>
                <p className="text-[13px] text-[#7a7a7a] leading-relaxed">{step.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </BentoCard>
    </div>
  );
}

