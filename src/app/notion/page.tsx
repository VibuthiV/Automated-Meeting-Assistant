import React from "react";
import {
  NotionLogo,
  Compass,
  CheckCircle,
  Warning,
  Key,
  Database
} from "@phosphor-icons/react/dist/ssr";
import fs from "fs";
import path from "path";
import dotenv from "dotenv";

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

export default function NotionSync() {
  const envPath = path.join(process.cwd(), ".env");
  let hasApiKey = false;
  let hasDbId = false;

  if (fs.existsSync(envPath)) {
    const envConfig = dotenv.parse(fs.readFileSync(envPath));
    if (envConfig.NOTION_API_KEY && envConfig.NOTION_API_KEY.trim() !== "") {
      hasApiKey = true;
    }
    if (envConfig.NOTION_DATABASE_ID && envConfig.NOTION_DATABASE_ID.trim() !== "") {
      hasDbId = true;
    }
  }

  const steps = [
    {
      title: "Create Notion Integration",
      desc: "Go to www.notion.so/my-integrations and create a new integration. Copy the 'Internal Integration Secret'."
    },
    {
      title: "Add API Key to .env",
      desc: "Paste your Internal Integration Secret into your .env file as NOTION_API_KEY=\"your_secret_here\"."
    },
    {
      title: "Get Database ID",
      desc: "Open your target Notion Database as a full page. Copy the 32-character string from the URL (between your workspace name and the ?v=...)."
    },
    {
      title: "Add Database ID to .env",
      desc: "Paste the database ID into your .env file as NOTION_DATABASE_ID=\"your_database_id_here\"."
    },
    {
      title: "Connect Integration to Database",
      desc: "In your Notion Database, click the ... menu at the top right, go to 'Connections', and search for your integration name to give it access."
    }
  ];

  return (
    <div className="py-20 md:py-24 px-6 md:px-12 lg:px-16 flex flex-col gap-10 bg-white min-h-screen max-w-6xl mx-auto">
      {/* ── Page Title ────────────────────────────────────────── */}
      <div className="flex flex-col gap-2">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-[11px] bg-[#f5f5f7] border border-[#e0e0e0] flex items-center justify-center text-[#0066cc]">
            <NotionLogo size={18} weight="fill" />
          </div>
          <h1 className="text-[28px] md:text-[34px] font-semibold tracking-tight text-[#1d1d1f] font-display">Notion Integration</h1>
        </div>
        <p className="text-[17px] leading-[1.47] text-[#7a7a7a] max-w-xl mt-1">
          Automate action item syncing by linking your Notion workspace. The bot pushes meeting tasks directly to your specified database.
        </p>
      </div>

      {/* ── Integration Status Cards ──────────────────────────── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6 w-full">
        
        {/* API Key Status */}
        <BentoCard>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-[11px] bg-[#f5f5f7] border border-[#e0e0e0] flex items-center justify-center text-[#1d1d1f]">
                <Key size={20} />
              </div>
              <div>
                <span className="text-[11px] font-semibold text-[#7a7a7a] uppercase tracking-wider block">API Token</span>
                <span className="text-[15px] font-semibold text-[#1d1d1f] mt-0.5 block font-display">NOTION_API_KEY</span>
              </div>
            </div>
            {hasApiKey ? (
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
            The integration secret allows the backend to authenticate with the Notion API.
          </p>
        </BentoCard>

        {/* Database ID status */}
        <BentoCard>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-[11px] bg-[#f5f5f7] border border-[#e0e0e0] flex items-center justify-center text-[#1d1d1f]">
                <Database size={20} />
              </div>
              <div>
                <span className="text-[11px] font-semibold text-[#7a7a7a] uppercase tracking-wider block">Database Target</span>
                <span className="text-[15px] font-semibold text-[#1d1d1f] mt-0.5 block font-display">NOTION_DATABASE_ID</span>
              </div>
            </div>
            {hasDbId ? (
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
            The ID of the specific database where meeting tasks will be inserted.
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
