"use client";
/* Walkable office: a visual layer only. It replays the backend Decision steps and never decides anything. */
import { useEffect, useRef, useState } from "react";
import type { Decision, Invoice } from "@/lib/types";

type Key = "inbox" | "library" | "agent" | "vault" | "wallet" | "owner";
type Station = { ax: number; ay: number; sx: number; sy: number; label: string; tip: string };
const W = 640, H = 260;
const ST: Record<Key, Station> = {
  inbox:   { ax: 60,  ay: 120, sx: 60,  sy: 178, label: "Inbox", tip: "Invoices arrive here. Their text is untrusted, even if it sounds like an order." },
  library: { ax: 186, ay: 112, sx: 186, sy: 178, label: "Contract library", tip: "The knowledge base. The agent searches clauses here and has to cite them." },
  agent:   { ax: 312, ay: 120, sx: 312, sy: 178, label: "Agent desk", tip: "The agent decides here. It can only call proposePayment() or flag()." },
  vault:   { ax: 450, ay: 120, sx: 380, sy: 178, label: "MandateVault", tip: "The smart contract. It checks every limit and cannot be talked into anything." },
  wallet:  { ax: 580, ay: 206, sx: 536, sy: 226, label: "Vendor wallet", tip: "Funds only ever go to the wallet held in the registry." },
  owner:   { ax: 574, ay: 62,  sx: 530, sy: 78,  label: "Owner desk", tip: "You co-sign exceptions here and can revoke the agent at any time." },
};

function create(cv: HTMLCanvasElement, setCap: (s: string) => void) {
  const cx = cv.getContext("2d")!;
  const reduce = !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  let scale = 1, now = 0, last = 0, raf = 0, near = "", alive = true;
  const courier = { x: ST.inbox.sx, y: ST.inbox.sy, tx: ST.inbox.sx, ty: ST.inbox.sy, moving: false, bubble: "", until: 0 };
  const player = { x: 500, y: 120, tx: 500, ty: 120, bubble: "", until: 0 };
  const gate = { mode: "idle", open: 0, target: 0, shake: 0, scan: 0 };
  let env = "normal", envShown = true, keyBroken = false, paid = 0, spawned = false;
  let coins: { t: number }[] = [];
  let keys: Record<string, boolean> = {};

  const say = (t: string, s = 2.4) => { courier.bubble = t; courier.until = now + s; };
  const go = (k: Key) => { courier.tx = ST[k].sx; courier.ty = ST[k].sy; };
  const cap = (k: Key, pre?: string) => setCap((pre ? pre + " " : "") + ST[k].label + ". " + ST[k].tip);
  const spawnCoins = () => { spawned = true; if (reduce) return; for (let i = 0; i < 4; i++) coins.push({ t: -i * 0.18 }); };

  function reset(kind: string, label: string) {
    env = kind; envShown = true; spawned = false; coins = [];
    gate.mode = "idle"; gate.target = 0; gate.shake = 0; gate.scan = 0;
    courier.x = courier.tx = ST.inbox.sx; courier.y = courier.ty = ST.inbox.sy; courier.bubble = ""; courier.until = 0;
    setCap(label);
  }
  function stage(title: string, who: string) {
    let k: Key | null = null;
    if (/revoke/i.test(title)) { keyBroken = true; gate.shake = 0.6; player.bubble = "Revoked"; player.until = now + 2.5; setCap("Owner presses Revoke agent. The session key is dead. The next payment cannot pass the gate."); return; }
    if (/pars|extract/i.test(title)) { k = "inbox"; say("Reading invoice"); }
    else if (/search|retriev|knowledge/i.test(title)) { k = "library"; say("Searching clauses"); }
    else if (/decid|decision|reason/i.test(title)) { k = "agent"; say("Deciding, citing"); }
    else if (/intent|post|sign|submit/i.test(title) && who !== "human") { k = "vault"; say("Signing intent"); }
    else if (/check|vault|registry|validat|flag/i.test(title) && who === "chain") { k = "vault"; gate.scan = 1.6; say("Contract checks"); }
    else if (/funds|transfer|settle|payout|paid/i.test(title)) { k = "wallet"; gate.mode = "open"; gate.target = 1; envShown = false; spawnCoins(); say("Paying out"); }
    else if (who === "human" || /wait|co-?sign|owner/i.test(title)) { k = "owner"; gate.mode = "pending"; say("Needs owner", 4); }
    else if (who === "chain") { k = "vault"; gate.scan = 1.6; say("Contract checks"); }
    if (k) { go(k); cap(k, title + "."); }
  }
  function outcome(kind: string) {
    if (kind === "paid") {
      if (!spawned) { gate.mode = "open"; gate.target = 1; envShown = false; spawnCoins(); go("wallet"); }
      say("Paid", 3); setCap("Gate open. The funds moved to the registered wallet.");
    } else if (kind === "reverted" || kind === "flagged" || kind === "cancelled") {
      gate.mode = "blocked"; gate.target = 0; gate.shake = 0.7; courier.tx = ST.vault.sx - 40; courier.ty = ST.vault.sy;
      say(kind === "flagged" ? "Flagged" : "Refused", 3.5); setCap("Gate shut. No funds moved.");
    } else {
      gate.mode = "pending"; gate.target = 0; go("owner"); say("Needs owner", 4); setCap("Gate locked. Waiting for the owner to decide.");
    }
  }
  function sync(revoked: boolean, count: number) { keyBroken = revoked; paid = count; }

  function fit() { const w = cv.clientWidth || W, d = window.devicePixelRatio || 1; cv.width = Math.round(w * d); cv.height = Math.round((w * H) / W * d); scale = cv.width / W; }
  const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(fit) : null;
  ro?.observe(cv); fit();

  const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
  const onClick = (e: MouseEvent) => { const r = cv.getBoundingClientRect(); player.tx = clamp(((e.clientX - r.left) / r.width) * W, 16, W - 16); player.ty = clamp(((e.clientY - r.top) / r.height) * H, 40, H - 16); };
  const MOVE = ["arrowup", "arrowdown", "arrowleft", "arrowright", "w", "a", "s", "d"];
  const onDown = (e: KeyboardEvent) => { const k = e.key.toLowerCase(); if (MOVE.includes(k)) { keys[k] = true; e.preventDefault(); } };
  const onUp = (e: KeyboardEvent) => { delete keys[e.key.toLowerCase()]; };
  const onBlur = () => { keys = {}; };
  cv.addEventListener("click", onClick); cv.addEventListener("keydown", onDown); cv.addEventListener("keyup", onUp); cv.addEventListener("blur", onBlur);

  type Mover = { x: number; y: number; tx: number; ty: number };
  function approach(o: Mover, dt: number, sp: number) {
    const dx = o.tx - o.x, dy = o.ty - o.y, d = Math.hypot(dx, dy);
    if (d < 1.2 || reduce) { o.x = o.tx; o.y = o.ty; return false; }
    const m = Math.min(d, sp * dt); o.x += (dx / d) * m; o.y += (dy / d) * m; return true;
  }
  function update(dt: number) {
    courier.moving = approach(courier, dt, 150);
    const vx = (keys.arrowright || keys.d ? 1 : 0) - (keys.arrowleft || keys.a ? 1 : 0);
    const vy = (keys.arrowdown || keys.s ? 1 : 0) - (keys.arrowup || keys.w ? 1 : 0);
    if (vx || vy) { player.x = clamp(player.x + vx * 120 * dt, 16, W - 16); player.y = clamp(player.y + vy * 120 * dt, 40, H - 16); player.tx = player.x; player.ty = player.y; }
    else approach(player, dt, 120);
    gate.open += (gate.target - gate.open) * Math.min(1, dt * 6);
    if (gate.shake > 0) gate.shake = Math.max(0, gate.shake - dt);
    if (gate.scan > 0) gate.scan = Math.max(0, gate.scan - dt);
    for (let i = coins.length - 1; i >= 0; i--) { coins[i].t += dt / 0.9; if (coins[i].t >= 1) coins.splice(i, 1); }
    let nm = "", best = 50;
    (Object.keys(ST) as Key[]).forEach((k) => { const d = Math.hypot(player.x - ST[k].ax, player.y - ST[k].ay); if (d < best) { best = d; nm = k; } });
    if (nm !== near) { near = nm; if (nm) cap(nm as Key, "You are at the"); }
  }

  function rr(x: number, y: number, w: number, h: number, r: number) { cx.beginPath(); cx.moveTo(x + r, y); cx.arcTo(x + w, y, x + w, y + h, r); cx.arcTo(x + w, y + h, x, y + h, r); cx.arcTo(x, y + h, x, y, r); cx.arcTo(x, y, x + w, y, r); cx.closePath(); }
  function txt(s: string, x: number, y: number, color: string, align: CanvasTextAlign = "center", size = 10, weight = 600) { cx.font = `${weight} ${size}px Inter, system-ui, sans-serif`; cx.fillStyle = color; cx.textAlign = align; cx.fillText(s, x, y); }
  type Cols = Record<"bg" | "surface" | "line" | "ink" | "ink2" | "accent" | "chain" | "chainSoft" | "ok" | "warn" | "bad", string>;
  function bubble(s: string, x: number, y: number, c: Cols) { cx.font = "600 10px Inter, system-ui, sans-serif"; const w = cx.measureText(s).width + 14; rr(x - w / 2, y - 14, w, 18, 5); cx.fillStyle = c.surface; cx.fill(); cx.strokeStyle = c.line; cx.lineWidth = 1; cx.stroke(); txt(s, x, y - 1, c.ink); }

  function draw() {
    const cs = getComputedStyle(document.documentElement); const g = (n: string) => cs.getPropertyValue(n).trim() || "#888";
    const c: Cols = { bg: g("--surface-2"), surface: g("--surface"), line: g("--line"), ink: g("--ink"), ink2: g("--ink-2"), accent: g("--accent"), chain: g("--chain"), chainSoft: g("--chain-soft"), ok: g("--ok"), warn: g("--warn"), bad: g("--bad") };
    cx.setTransform(scale, 0, 0, scale, 0, 0); cx.clearRect(0, 0, W, H);
    cx.fillStyle = c.bg; cx.fillRect(0, 0, W, H);
    cx.strokeStyle = c.line; cx.lineWidth = 1; cx.globalAlpha = 0.45;
    for (let x = 0; x <= W; x += 32) { cx.beginPath(); cx.moveTo(x, 0); cx.lineTo(x, H); cx.stroke(); }
    for (let y = 0; y <= H; y += 32) { cx.beginPath(); cx.moveTo(0, y); cx.lineTo(W, y); cx.stroke(); }
    cx.globalAlpha = 1;
    cx.setLineDash([4, 6]); cx.strokeStyle = c.ink2; cx.globalAlpha = 0.55; cx.lineWidth = 2;
    cx.beginPath(); cx.moveTo(ST.inbox.sx, 178); cx.lineTo(ST.vault.sx, 178); cx.lineTo(ST.wallet.sx, ST.wallet.sy); cx.stroke();
    cx.beginPath(); cx.moveTo(ST.vault.sx, 178); cx.lineTo(ST.vault.sx + 60, 100); cx.lineTo(ST.owner.sx, ST.owner.sy); cx.stroke();
    cx.setLineDash([]); cx.globalAlpha = 1; cx.lineWidth = 1;

    rr(30, 100, 60, 38, 5); cx.fillStyle = c.surface; cx.fill(); cx.strokeStyle = c.line; cx.stroke();
    for (let i = 0; i < 3; i++) { rr(38 + i * 3, 106 + i * 6, 40, 8, 2); cx.fillStyle = i === 2 && env === "attack" && envShown ? c.bad : c.line; cx.fill(); }
    txt("Inbox", 60, 154, c.ink2);
    rr(150, 78, 72, 60, 5); cx.fillStyle = c.surface; cx.fill(); cx.strokeStyle = c.line; cx.stroke();
    const cols = [c.accent, c.chain, c.ink2, c.warn];
    for (let r = 0; r < 3; r++) { cx.strokeStyle = c.line; cx.beginPath(); cx.moveTo(154, 98 + r * 18); cx.lineTo(218, 98 + r * 18); cx.stroke(); for (let b = 0; b < 6; b++) { cx.fillStyle = cols[(b + r) % 4]; cx.fillRect(156 + b * 10, 84 + r * 18, 6, 13); } }
    txt("Contract library", 186, 154, c.ink2);
    rr(280, 112, 64, 28, 5); cx.fillStyle = c.surface; cx.fill(); cx.strokeStyle = c.line; cx.stroke();
    rr(294, 84, 36, 26, 4); cx.fillStyle = c.ink; cx.fill(); rr(298, 88, 28, 18, 2); cx.fillStyle = c.accent; cx.globalAlpha = 0.85; cx.fill(); cx.globalAlpha = 1;
    txt("Agent desk", 312, 154, c.ink2);

    const sh = gate.shake > 0 ? Math.sin(now * 70) * 3 * (gate.shake / 0.7) : 0;
    cx.save(); cx.translate(sh, 0);
    rr(410, 66, 80, 104, 8); cx.fillStyle = c.chainSoft; cx.fill(); cx.strokeStyle = c.chain; cx.lineWidth = 2; cx.stroke(); cx.lineWidth = 1;
    rr(418, 84, 64, 72, 4); cx.fillStyle = c.ink; cx.globalAlpha = 0.88; cx.fill(); cx.globalAlpha = 1;
    const gc = gate.mode === "open" ? c.ok : gate.mode === "blocked" ? c.bad : gate.mode === "pending" ? c.warn : c.ink2;
    const bh = 72 * (1 - gate.open * 0.9);
    cx.globalAlpha = keyBroken ? 0.35 : 1; cx.fillStyle = gc;
    for (let j = 0; j < 6; j++) cx.fillRect(423 + j * 11, 84, 5, bh);
    cx.globalAlpha = 1;
    if (gate.scan > 0) { const yy = 84 + ((now * 1.8) % 1) * 72; cx.fillStyle = c.chain; cx.globalAlpha = 0.9; cx.fillRect(418, yy, 64, 2); cx.globalAlpha = 1; }
    if (gate.mode === "pending") { rr(442, 112, 16, 14, 3); cx.fillStyle = c.warn; cx.fill(); cx.strokeStyle = c.warn; cx.lineWidth = 2; cx.beginPath(); cx.arc(450, 112, 5, Math.PI, 0); cx.stroke(); cx.lineWidth = 1; }
    const kc = keyBroken ? c.bad : c.ok; rr(418, 72, 64, 10, 3); cx.fillStyle = kc; cx.globalAlpha = 0.18; cx.fill(); cx.globalAlpha = 1;
    txt(keyBroken ? "KEY REVOKED" : "KEY ACTIVE", 450, 80, kc, "center", 8, 700);
    cx.restore();
    txt("MandateVault", 450, 186, c.chain);

    rr(550, 184, 60, 40, 6); cx.fillStyle = c.surface; cx.fill(); cx.strokeStyle = c.line; cx.stroke();
    const pile = Math.min(6, paid);
    for (let p = 0; p < pile; p++) { cx.beginPath(); cx.ellipse(566 + (p % 3) * 14, 214 - Math.floor(p / 3) * 8, 6, 3, 0, 0, 6.3); cx.fillStyle = c.warn; cx.fill(); }
    txt("Vendor wallet", 580, 238, c.ink2);
    rr(542, 44, 64, 24, 5); cx.fillStyle = c.surface; cx.fill(); cx.strokeStyle = c.line; cx.stroke();
    rr(562, 34, 24, 14, 3); cx.fillStyle = c.accent; cx.globalAlpha = 0.8; cx.fill(); cx.globalAlpha = 1;
    txt("Owner desk", 574, 82, c.ink2);

    coins.forEach((k) => { if (k.t < 0) return; const x1 = 490 + 90 * k.t, y1 = 120 + 86 * k.t - Math.sin(k.t * Math.PI) * 30; cx.beginPath(); cx.arc(x1, y1, 5, 0, 6.3); cx.fillStyle = c.warn; cx.fill(); cx.strokeStyle = c.surface; cx.stroke(); });

    const bob = reduce ? 0 : courier.moving ? Math.sin(now * 14) * 1.6 : Math.sin(now * 3) * 0.8;
    cx.save(); cx.translate(courier.x, courier.y);
    cx.fillStyle = c.ink; cx.globalAlpha = 0.15; cx.beginPath(); cx.ellipse(0, 2, 11, 4, 0, 0, 6.3); cx.fill(); cx.globalAlpha = 1;
    cx.fillStyle = c.ink2; cx.fillRect(-6, -6, 4, 6); cx.fillRect(2, -6, 4, 6);
    rr(-9, -26 + bob, 18, 20, 5); cx.fillStyle = c.accent; cx.fill();
    rr(-8, -39 + bob, 16, 13, 4); cx.fillStyle = c.accent; cx.fill();
    cx.fillStyle = c.surface; cx.beginPath(); cx.arc(-3, -33 + bob, 2.1, 0, 6.3); cx.arc(3, -33 + bob, 2.1, 0, 6.3); cx.fill();
    cx.strokeStyle = c.accent; cx.lineWidth = 2; cx.beginPath(); cx.moveTo(0, -39 + bob); cx.lineTo(0, -45 + bob); cx.stroke(); cx.lineWidth = 1;
    if (envShown) { const ec = env === "attack" ? c.bad : env === "wallet" ? c.warn : c.surface; rr(6, -22 + bob, 15, 11, 2); cx.fillStyle = ec; cx.fill(); cx.strokeStyle = env === "normal" ? c.ink2 : ec; cx.stroke(); cx.strokeStyle = env === "normal" ? c.ink2 : c.surface; cx.beginPath(); cx.moveTo(6, -22 + bob); cx.lineTo(13.5, -16 + bob); cx.lineTo(21, -22 + bob); cx.stroke(); }
    cx.restore();
    if (courier.until > now && courier.bubble) bubble(courier.bubble, courier.x, courier.y - 52, c);

    cx.save(); cx.translate(player.x, player.y);
    cx.fillStyle = c.ink; cx.globalAlpha = 0.15; cx.beginPath(); cx.ellipse(0, 2, 10, 4, 0, 0, 6.3); cx.fill(); cx.globalAlpha = 1;
    rr(-7, -22, 14, 18, 6); cx.fillStyle = c.ink; cx.fill();
    cx.beginPath(); cx.arc(0, -29, 6, 0, 6.3); cx.fillStyle = c.ink2; cx.fill();
    cx.restore();
    txt("You", player.x, player.y + 14, c.ink2, "center", 9, 600);
    if (player.until > now && player.bubble) bubble(player.bubble, player.x, player.y - 42, c);
  }
  function frame(t: number) { if (!alive) return; now = t / 1000; const dt = Math.min(0.05, now - last); last = now; update(dt); draw(); raf = requestAnimationFrame(frame); }
  raf = requestAnimationFrame((t) => { last = t / 1000; frame(t); });

  return {
    reset, stage, outcome, sync,
    destroy() { alive = false; cancelAnimationFrame(raf); ro?.disconnect(); cv.removeEventListener("click", onClick); cv.removeEventListener("keydown", onDown); cv.removeEventListener("keyup", onUp); cv.removeEventListener("blur", onBlur); },
  };
}

type World = ReturnType<typeof create>;

export default function OfficeView({
  invoice, decision, outcomeKind, revoked, paidCount,
}: { invoice: Invoice | null; decision: Decision | null; outcomeKind: string | null; revoked: boolean; paidCount: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const world = useRef<World | null>(null);
  const [cap, setCap] = useState("Walk around: click the floor or use the arrow keys. Process an invoice and follow the robot.");

  useEffect(() => {
    if (!ref.current) return;
    world.current = create(ref.current, setCap);
    return () => { world.current?.destroy(); world.current = null; };
  }, []);

  useEffect(() => { world.current?.sync(revoked, paidCount); }, [revoked, paidCount]);

  useEffect(() => {
    const w = world.current; if (!w) return;
    const kind = decision && (decision.injection_detected || decision.retrieved.some((r) => r.untrusted)) ? "attack"
      : decision && decision.contract.result === "held" ? "wallet" : "normal";
    w.reset(kind, invoice ? `Follow the robot carrying ${invoice.number}.` : "Pick an invoice, then process it.");
    if (!decision) return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const timers: ReturnType<typeof setTimeout>[] = [];
    decision.steps.forEach((s, i) => timers.push(setTimeout(() => w.stage(s.title, s.who), reduce ? 0 : (i + 1) * 650)));
    timers.push(setTimeout(() => w.outcome(decision.contract.result), reduce ? 0 : (decision.steps.length + 1) * 650));
    return () => timers.forEach(clearTimeout);
  }, [decision, invoice?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // after an owner decision, show the resulting gate state
  useEffect(() => { if (outcomeKind && decision) world.current?.outcome(outcomeKind); }, [outcomeKind]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="world">
      <canvas ref={ref} width={640} height={260} tabIndex={0} role="img"
        aria-label="Top-down office. The agent robot carries the invoice from the inbox to the contract library, the agent desk and the MandateVault gate. Click the floor or use the arrow keys to walk around." />
      <span className="world-hint">Click the floor or use arrow keys to walk</span>
      <div className="world-cap" aria-live="polite">{cap}</div>
    </div>
  );
}
