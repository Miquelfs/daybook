"use client";

// chessground (Lichess's board) wrapped for React: the parent owns the position; the board only reports moves.
import { useEffect, useRef } from "react";
import { Chessground } from "chessground";
import type { Api } from "chessground/api";
import type { Key, Color } from "chessground/types";
import type { DrawShape } from "chessground/draw";
import "chessground/assets/chessground.base.css";
import "chessground/assets/chessground.brown.css";
import "chessground/assets/chessground.cburnett.css";

export type BoardShape = { orig: string; dest?: string; brush: string };

export function Board({ fen, orientation, turnColor, lastMove, check, dests, onMove, shapes }: {
  fen: string;
  orientation: Color;
  turnColor: Color;
  lastMove?: [string, string] | null;
  check?: boolean;
  /** Legal moves for the side that may move now; null = the board is locked. */
  dests: Map<string, string[]> | null;
  onMove: (orig: string, dest: string) => void;
  shapes?: BoardShape[];
}) {
  const el = useRef<HTMLDivElement>(null);
  const api = useRef<Api | null>(null);
  const moveRef = useRef(onMove);
  moveRef.current = onMove;

  useEffect(() => {
    if (!el.current) return;
    api.current = Chessground(el.current, {
      animation: { duration: 180 },
      highlight: { lastMove: true, check: true },
      drawable: { enabled: true, visible: true },
      movable: { free: false, showDests: true, events: { after: (o, d) => moveRef.current(o, d) } },
      premovable: { enabled: false },
    });
    const ro = new ResizeObserver(() => api.current?.redrawAll());
    ro.observe(el.current);
    return () => { ro.disconnect(); api.current?.destroy(); api.current = null; };
  }, []);

  useEffect(() => {
    api.current?.set({
      fen, orientation, turnColor,
      lastMove: lastMove ? (lastMove as Key[]) : undefined,
      check: check ? turnColor : false,
      movable: { color: dests ? turnColor : undefined, dests: (dests ?? new Map()) as Map<Key, Key[]> },
    });
  }, [fen, orientation, turnColor, lastMove, check, dests]);

  useEffect(() => {
    api.current?.setAutoShapes((shapes ?? []) as DrawShape[]);
  }, [shapes, fen]);

  return (
    <div className="w-full aspect-square rounded-lg overflow-hidden">
      <div ref={el} className="w-full h-full" />
    </div>
  );
}
