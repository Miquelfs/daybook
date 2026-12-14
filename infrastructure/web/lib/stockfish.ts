// Stockfish in the browser (public/stockfish, the 1.8 MB "lite single-threaded" WASM build — no special
// headers needed). Explore mode runs here, on the phone, not on the Pi's one CPU: every legal move of a
// position, with its evaluation, in ~1.5 s. One worker, one search at a time; a newer request stops the
// older one. Results are cached per position for the session.

export type EngineMove = { uci: string; cp: number; mate: number | null; pv: string[] };
export type EngineResult = { fen: string; moves: EngineMove[] };   // side to move's point of view, best first

const ENGINE_URL = "/stockfish/stockfish-19-lite-single.js";
const MOVETIME_MS = 1500;
const MAX_PV = 30;

type Job = { fen: string; multipv: number; stopped?: boolean; resolve: (r: EngineResult) => void; reject: (e: Error) => void };

class Engine {
  private worker: Worker | null = null;
  private ready: Promise<void> | null = null;
  private running: Job | null = null;
  private queued: Job | null = null;
  private lines = new Map<number, EngineMove>();
  private cache = new Map<string, EngineResult>();

  private start(): Promise<void> {
    if (this.ready) return this.ready;
    this.ready = new Promise((resolve, reject) => {
      try {
        this.worker = new Worker(ENGINE_URL);
      } catch (e) {
        reject(e instanceof Error ? e : new Error(String(e)));
        return;
      }
      this.worker.onmessage = (ev: MessageEvent) => {
        const line = String(ev.data);
        if (line === "uciok") { this.worker!.postMessage("isready"); return; }
        if (line === "readyok" && !this.running) { resolve(); return; }
        this.onLine(line);
      };
      this.worker.onerror = (e) => reject(new Error(e.message || "engine failed to load"));
      this.worker.postMessage("uci");
    });
    return this.ready;
  }

  private onLine(line: string) {
    const job = this.running;
    if (!job) return;
    if (line.startsWith("info") && line.includes(" pv ") && line.includes(" score ")) {
      const t = line.split(" ");
      const at = (k: string) => t.indexOf(k);
      const mpv = at("multipv") >= 0 ? Number(t[at("multipv") + 1]) : 1;
      const kind = t[at("score") + 1], val = Number(t[at("score") + 2]);
      if (t.includes("lowerbound") || t.includes("upperbound")) return;
      const pv = t.slice(at("pv") + 1);
      const mate = kind === "mate" ? val : null;
      const cp = kind === "mate" ? (val > 0 ? 10000 - val : -10000 - val) : val;
      this.lines.set(mpv, { uci: pv[0], cp, mate, pv: pv.slice(0, 8) });
    } else if (line.startsWith("bestmove")) {
      const moves = [...this.lines.values()].sort((a, b) => b.cp - a.cp);
      const res = { fen: job.fen, moves };
      this.running = null;
      this.lines.clear();
      if (!job.stopped && (moves.length || line.includes("(none)"))) this.cache.set(job.fen, res);   // never a cut-short search
      job.resolve(res);
      this.next();
    }
  }

  private next() {
    if (this.running || !this.queued || !this.worker) return;
    const job = this.queued;
    this.queued = null;
    this.running = job;
    this.lines.clear();
    this.worker.postMessage(`setoption name MultiPV value ${job.multipv}`);
    this.worker.postMessage(`position fen ${job.fen}`);
    this.worker.postMessage(`go movetime ${MOVETIME_MS}`);
  }

  /** Every legal move (up to MAX_PV) of `fen`, best first. `legal` = the number of legal moves. */
  async analyse(fen: string, legal: number): Promise<EngineResult> {
    const hit = this.cache.get(fen);
    if (hit) return hit;
    if (legal === 0) return { fen, moves: [] };
    await this.start();
    return new Promise((resolve, reject) => {
      if (this.queued) this.queued.reject(new Error("superseded"));
      this.queued = { fen, multipv: Math.min(legal, MAX_PV), resolve, reject };
      if (this.running) { this.running.stopped = true; this.worker!.postMessage("stop"); }   // its bestmove arrives, then ours starts
      else this.next();
    });
  }
}

let engine: Engine | null = null;

export function browserEngine(): Engine {
  if (!engine) engine = new Engine();
  return engine;
}
