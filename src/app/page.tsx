"use client";

import React, { useState, useEffect, useRef } from "react";
import Link from "next/link";
import {
  Rocket,
  Archive,
  CalendarBlank,
  FilePdf,
  FileDoc,
  Clock,
  ArrowRight,
  WifiHigh,
} from "@phosphor-icons/react";

interface Report {
  filename: string;
  type: "pdf" | "docx";
  date: string;
  time: string;
  timestamp: number;
  size: string;
}

const HERO_TEXT = "Synthesize your meetings into valuable actions!";

export default function Dashboard() {
  const [reports, setReports] = useState<Report[]>([]);
  const [loading, setLoading] = useState(true);
  const [botRunning, setBotRunning] = useState(false);

  // Typing effect for hero headline
  const [typedText, setTypedText] = useState("");
  const [typingDone, setTypingDone] = useState(false);
  const charIndexRef = useRef(0);

  useEffect(() => {
    const delay = setTimeout(() => {
      const interval = setInterval(() => {
        const next = charIndexRef.current + 1;
        setTypedText(HERO_TEXT.slice(0, next));
        charIndexRef.current = next;
        if (next >= HERO_TEXT.length) {
          clearInterval(interval);
          setTypingDone(true);
        }
      }, 38);
      return () => clearInterval(interval);
    }, 300);
    return () => clearTimeout(delay);
  }, []);

  // Fetch reports list on mount
  useEffect(() => {
    async function loadData() {
      try {
        const reportsRes = await fetch("/api/reports");
        if (reportsRes.ok) {
          const reportsData = await reportsRes.json();
          setReports(reportsData.reports || []);
        }

        const statusRes = await fetch("/status");
        if (statusRes.ok) {
          const statusData = await statusRes.json();
          setBotRunning(statusData.running);
        }
      } catch (err) {
        console.error("Failed to load dashboard data:", err);
      } finally {
        setLoading(false);
      }
    }
    loadData();
  }, []);

  // Filter unique reports by timestamp base (since PDF and DOCX share name minus extension)
  const uniqueReports = React.useMemo(() => {
    const map = new Map<string, { pdf?: Report; docx?: Report; date: string; time: string }>();
    reports.forEach((rep) => {
      const baseName = rep.filename.replace(/\.(pdf|docx)$/, "");
      const existing = map.get(baseName) || { date: rep.date, time: rep.time };
      if (rep.type === "pdf") existing.pdf = rep;
      if (rep.type === "docx") existing.docx = rep;
      map.set(baseName, existing);
    });
    return Array.from(map.values()).slice(0, 4);
  }, [reports]);

  return (
    <div className="py-20 md:py-24 px-6 md:px-12 lg:px-16 flex flex-col gap-20 bg-white min-h-screen max-w-6xl mx-auto">
      
      {/* ── Hero section ──────────────── */}
      <section className="flex flex-col gap-5 items-start max-w-4xl">
        <h1 className="text-[40px] md:text-[56px] font-semibold tracking-tight text-[#1d1d1f] leading-[1.07] max-w-3xl font-display">
          {typedText}
          {!typingDone && (
            <span
              className="inline-block w-[3px] h-[0.85em] bg-[#0066cc] ml-1 align-middle"
              style={{ animation: "blink 0.8s step-start infinite" }}
            />
          )}
        </h1>
        
        <p className="text-[17px] leading-[1.47] text-[#7a7a7a] max-w-xl">
          Deploy an autonomous bot that joins, records, and transcribes your Zoom, Meet, and Teams calls. Instantly extract summaries, deadlines, and push action items directly to Google Calendar.
        </p>
        
        {botRunning && (
          <div className="flex items-center gap-3 bg-[#f5f5f7] border border-[#e0e0e0] px-4 py-2.5 rounded-full w-full sm:w-max mt-2">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#0066cc] opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-[#0066cc]"></span>
            </span>
            <span className="text-[13px] font-medium text-[#1d1d1f]">Meeting bot is active</span>
            <Link href="/extractor" className="text-[13px] font-semibold text-[#0066cc] flex items-center gap-1 hover:underline ml-2">
              <span>Track Pipeline</span>
              <ArrowRight size={12} />
            </Link>
          </div>
        )}
      </section>

      {/* ── System Metrics Widgets (Store Card Style) ────────────────────────────── */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-6 w-full">
        <div className="bg-white border border-[#e0e0e0] rounded-[18px] p-6 flex flex-col gap-2">
          <span className="text-[11px] font-semibold text-[#7a7a7a] uppercase tracking-wider">Processed Meetings</span>
          <span className="text-[34px] font-semibold text-[#1d1d1f] tracking-tight leading-none mt-1">{uniqueReports.length}</span>
          <span className="text-[13px] text-[#7a7a7a] mt-1">Total extractions on disk</span>
        </div>

        <div className="bg-white border border-[#e0e0e0] rounded-[18px] p-6 flex flex-col gap-2">
          <span className="text-[11px] font-semibold text-[#7a7a7a] uppercase tracking-wider">Sync Integrations</span>
          <span className="text-[34px] font-semibold text-[#1d1d1f] tracking-tight leading-none mt-1">Google Cal</span>
          <span className="text-[13px] text-[#7a7a7a] mt-1">Auto-transfers deadlines</span>
        </div>

        <div className="bg-white border border-[#e0e0e0] rounded-[18px] p-6 flex flex-col gap-2">
          <span className="text-[11px] font-semibold text-[#7a7a7a] uppercase tracking-wider">Bot Status</span>
          <div className="flex items-center gap-2 mt-1">
            <span
              className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
              style={{ background: botRunning ? "#34c759" : "#8e8e93" }}
            />
            <span className="text-[24px] font-semibold text-[#1d1d1f] tracking-tight leading-none">
              {botRunning ? "Active" : "Idle"}
            </span>
          </div>
          <span className="text-[13px] text-[#7a7a7a] mt-1">
            {botRunning ? "Session in progress" : "Ready to deploy"}
          </span>
        </div>
      </section>

      {/* ── Quick Action Cards (Parchment grid with no shadows) ──────────────────── */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-6 w-full">
        {/* Launch Card */}
        <div className="bg-[#f5f5f7] rounded-[18px] border border-[#e0e0e0] p-6 flex flex-col justify-between min-h-[280px] gap-8">
          <div className="flex flex-col gap-3">
            <div className="w-10 h-10 rounded-[11px] bg-white border border-[#e0e0e0] text-[#0066cc] flex items-center justify-center">
              <Rocket size={20} weight="fill" />
            </div>
            <h3 className="text-[17px] font-semibold text-[#1d1d1f] tracking-tight font-display">Launch Meeting Bot</h3>
            <p className="text-[13px] text-[#7a7a7a] leading-relaxed">
              Connect the bot to Google Meet, Zoom, or Teams, or upload a local file to process audio.
            </p>
          </div>
          <Link
            href="/extractor"
            className="w-full bg-[#0066cc] hover:bg-[#0071e3] text-white rounded-full py-3 px-6 text-[14px] font-medium transition-all text-center apple-active-scale"
          >
            Deploy Extractor
          </Link>
        </div>

        {/* Reports Card */}
        <div className="bg-[#f5f5f7] rounded-[18px] border border-[#e0e0e0] p-6 flex flex-col justify-between min-h-[280px] gap-8">
          <div className="flex flex-col gap-3">
            <div className="w-10 h-10 rounded-[11px] bg-white border border-[#e0e0e0] text-[#1d1d1f] flex items-center justify-center">
              <Archive size={20} weight="fill" />
            </div>
            <h3 className="text-[17px] font-semibold text-[#1d1d1f] tracking-tight font-display">Reports Archive</h3>
            <p className="text-[13px] text-[#7a7a7a] leading-relaxed">
              Access and download all past meeting transcriptions, summaries, and synced calendar lists.
            </p>
          </div>
          <Link
            href="/reports"
            className="w-full border border-[#0066cc] text-[#0066cc] rounded-full py-3 px-6 text-[14px] font-medium transition-all text-center hover:bg-[#0066cc]/5 apple-active-scale"
          >
            Open Archive
          </Link>
        </div>

        {/* Calendar Card */}
        <div className="bg-[#f5f5f7] rounded-[18px] border border-[#e0e0e0] p-6 flex flex-col justify-between min-h-[280px] gap-8">
          <div className="flex flex-col gap-3">
            <div className="w-10 h-10 rounded-[11px] bg-white border border-[#e0e0e0] text-[#1d1d1f] flex items-center justify-center">
              <CalendarBlank size={20} weight="fill" />
            </div>
            <h3 className="text-[17px] font-semibold text-[#1d1d1f] tracking-tight font-display">Calendar Sync</h3>
            <p className="text-[13px] text-[#7a7a7a] leading-relaxed">
              Configure calendar credentials and verify task syncing settings for your account.
            </p>
          </div>
          <Link
            href="/calendar"
            className="w-full border border-[#0066cc] text-[#0066cc] rounded-full py-3 px-6 text-[14px] font-medium transition-all text-center hover:bg-[#0066cc]/5 apple-active-scale"
          >
            Manage Integration
          </Link>
        </div>
      </section>

      {/* ── Recent Extractions Table/List ────────────────────── */}
      <section className="flex flex-col gap-6 w-full">
        <div className="flex justify-between items-center border-b border-[#e0e0e0] pb-3">
          <div className="flex items-center gap-2.5">
            <Clock size={18} className="text-[#0066cc]" />
            <h3 className="text-[17px] font-semibold text-[#1d1d1f] font-display">Recent Extractions</h3>
          </div>
          <Link href="/reports" className="text-[13px] font-semibold text-[#0066cc] hover:underline">
            View All
          </Link>
        </div>

        {loading ? (
          <div className="flex flex-col gap-4">
            <div className="h-16 w-full bg-[#f5f5f7] animate-pulse rounded-[18px] border border-[#e0e0e0]" />
            <div className="h-16 w-full bg-[#f5f5f7] animate-pulse rounded-[18px] border border-[#e0e0e0]" />
          </div>
        ) : uniqueReports.length > 0 ? (
          <div className="flex flex-col gap-4">
            {uniqueReports.map((item, idx) => (
              <div
                key={idx}
                className="flex flex-col sm:flex-row sm:items-center justify-between border border-[#e0e0e0] p-5 rounded-[18px] bg-white gap-4 hover:bg-[#f5f5f7]/40 transition-all"
              >
                <div className="flex flex-col gap-1">
                  <span className="text-[15px] font-semibold text-[#1d1d1f]">
                    Meeting Session {idx + 1}
                  </span>
                  <div className="text-[12px] text-[#7a7a7a]">
                    <span>📅 {item.date} at {item.time}</span>
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  {item.pdf && (
                    <a
                      href={`/api/download?file=${item.pdf.filename}`}
                      className="flex items-center gap-1.5 px-4 py-2 bg-[#fafafc] hover:bg-[#f5f5f7] text-[#1d1d1f] rounded-[11px] text-[13px] font-medium border border-[#e0e0e0] transition-all apple-active-scale"
                    >
                      <FilePdf size={16} className="text-red-500" weight="fill" />
                      <span>Download PDF</span>
                    </a>
                  )}
                  {item.docx && (
                    <a
                      href={`/api/download?file=${item.docx.filename}`}
                      className="flex items-center gap-1.5 px-4 py-2 bg-[#fafafc] hover:bg-[#f5f5f7] text-[#1d1d1f] rounded-[11px] text-[13px] font-medium border border-[#e0e0e0] transition-all apple-active-scale"
                    >
                      <FileDoc size={16} className="text-blue-500" weight="fill" />
                      <span>Download Word</span>
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="border border-dashed border-[#e0e0e0] rounded-[18px] p-10 flex flex-col items-center justify-center gap-3 text-center">
            <span className="text-[14px] font-semibold text-[#1d1d1f]">No meeting extractions found</span>
            <p className="text-[13px] text-[#7a7a7a] max-w-xs leading-normal">
              Deploy your first bot or process a local file to populate your dashboard logs.
            </p>
          </div>
        )}
      </section>
      
    </div>
  );
}

