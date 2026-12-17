import { api, fmtDuration, fmtDistance, fmtPace, activityIcon } from "@/lib/api";
import { RemoveActivity } from "@/components/activity/RemoveActivity";
import type { ActivityDetail, ActivityComputedMetrics, ActivityAnalysis, ActivityImpact, ActivityEffort, ActivityStory, RideProfile } from "@/lib/api";
import { notFound } from "next/navigation";
import Link from "next/link";
import { ActivityHero } from "@/components/activity/ActivityHero";
import { ActivityTitle } from "@/components/activity/ActivityTitle";
import { HighlightsCard } from "@/components/activity/HighlightsCard";
import { RideProfileCard } from "@/components/activity/RideProfileCard";
import { ActivityWind } from "@/components/ActivityWind";
import { ActivityAnalysisCards } from "@/components/activity/ActivityAnalysisCards";
import { BikePicker } from "@/components/activity/BikePicker";
import { TrainingImpactCard } from "@/components/activity/TrainingImpactCard";
import { GymSessionCard } from "@/components/activity/GymSessionCard";
import { PlanLinkCard, LinkedPlanBar, PlanMatchSuggestion } from "@/components/activity/PlanLink";
import { ActivityCharts } from "@/components/ActivityCharts";
import { ActivityNotes } from "@/components/ActivityNotes";
import { TennisSessionPanel } from "@/components/TennisSessionPanel";
import { WithPicker } from "@/components/plan/WithPicker";
import { ActivitySplitsChart } from "@/components/ActivitySplitsChart";
import { BestEffortsCard, SameRouteCard } from "@/components/activity/EffortsCards";
import { PlannedVsActual } from "@/components/PlannedVsActual";
import { PowerBlocks } from "@/components/activity/PowerBlocks";
import { FitFileCard } from "@/components/activity/FitFileCard";
import { SPORT_COLORS, activityTypeLabel, sportOf, usesElapsed } from "@/lib/sport";
import { ColSign, hms, ordinal } from "@/components/training/ColSign";
import { ActivityRouteReview } from "@/components/omyra/coll/RideReview";

/** The TSS that counts toward fitness / fatigue: Garmin's power TSS, else Daybook's heart-rate TSS. */
function tssOf(a: { training_stress_score: number | null; computed?: { hr_tss: number | null } | null }): number | null {
  return a.training_stress_score || a.computed?.hr_tss || null;
}

/** A ride Coll recorded on one of its routes → that route on the Coll tab. */
function collRoute(a: ActivityDetail): { label: string; href: string } | null {
  if (a.source !== "coll" || !a.raw_payload) return null;
  try {
    const c = JSON.parse(a.raw_payload)?.course;
    return c?.id ? { label: c.name, href: `/omyra?tab=coll&course=${c.id}` } : null;
  } catch {
    return null;
  }
}

interface Props {
  params: Promise<{ id: string }>;
}

function StatBlock({ label, value }: { label: string; value: string | null }) {
  if (!value || value === "—") return null;
  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs text-[#52525B] uppercase tracking-widest">{label}</span>
      <span className="text-xl font-semibold tabular-nums">{value}</span>
    </div>
  );
}

/** Strain 0–21 — computed from heart-rate zones automatically, nothing to enter. */
function StrainChip({ strain }: { strain: NonNullable<ActivityImpact["strain"]> }) {
  const pct = (Math.min(21, strain.value) / 21) * 100;
  return (
    <div className="mt-5 flex items-center gap-4">
      <div className="shrink-0">
        <span className="text-xs text-[#52525B] uppercase tracking-widest">Strain</span>
        <p className="text-xl font-semibold tabular-nums">
          {strain.value.toFixed(1)} <span className="text-sm font-normal text-[#71717A]">/ 21 · {strain.label}</span>
        </p>
      </div>
      <div className="flex-1 min-w-0 pt-4">
        <div className="relative h-1.5 rounded-full bg-[#18181B] overflow-hidden">
          <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${pct}%`, background: "var(--viz-i4)" }} />
        </div>
        <p className="text-[10px] text-[#71717A] mt-1">from time in each heart-rate zone · light &lt;10 · moderate &lt;14 · high &lt;18 · all out</p>
      </div>
    </div>
  );
}

/** Cols this ride went over, as summit signs — first times stand out. */
function ColsChips({ cols }: { cols: NonNullable<ActivityImpact["cols"]> }) {
  return (
    <div className="mt-5">
      <span className="text-xs text-[#52525B] uppercase tracking-widest">Cols</span>
      <div className="grid grid-cols-3 sm:grid-cols-5 gap-2.5 mt-2">
        {cols.map((c) => (
          <ColSign key={c.osm_id} size="sm" name={c.name} ele={c.ele} href="/omyra?tab=cols"
                   footer={c.first_time ? <b style={{ color: "#B91C1C" }}>first time ✦</b> : <>{ordinal(c.nth)} time</>} />
        ))}
      </div>
    </div>
  );
}

/** Each real climb in this ride: how long, how steep, how fast (VAM), and how it compares. */
function ClimbsCard({ climbs }: { climbs: NonNullable<ActivityImpact["climbs"]> }) {
  return (
    <section className="mb-8">
      <SectionLabel>Climbs</SectionLabel>
      <div className="bg-[#0D0D0F] border border-[#27272A] rounded-2xl divide-y divide-[#18181B] overflow-hidden">
        {climbs.map((c) => (
          <div key={c.key + c.secs} className="flex items-center gap-3 px-4 py-3">
            <div className="w-[4.5rem] shrink-0"><ColSign size="sm" name="" ele={c.top_ele} kind={c.kind} /></div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium truncate">
                {c.name}
                {c.first_time && <span className="ml-2 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#F59E0B]/15 text-[#F59E0B]">first time</span>}
                {c.best_vam && <span className="ml-2 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#F59E0B]/15 text-[#F59E0B]">best VAM</span>}
              </p>
              <p className="text-xs text-[#71717A] tabular-nums">
                {c.length_km} km · +{c.gain_m} m · {c.avg_pct}% (max {c.max_pct}%){c.side ? ` · from ${c.side}` : ""}
              </p>
            </div>
            <div className="text-right shrink-0 tabular-nums">
              <p className="text-sm font-semibold">{hms(c.secs)}</p>
              <p className="text-[11px] text-[#71717A]">{c.vam ? `${c.vam} m/h` : ""}{!c.first_time ? ` · ${ordinal(c.nth)}` : ""}</p>
              {c.wkg != null && (
                <p className="text-[11px] text-[#A1A1AA]" title="estimated from gain, length and time">
                  ~{c.est_w} W · <b className="text-[#FAFAFA]">{c.wkg.toFixed(2)} W/kg</b>
                </p>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-xs text-[#52525B] uppercase tracking-widest mb-3">{children}</p>
  );
}

function decouplingColor(pct: number): string {
  if (pct < 5) return "text-emerald-400";
  if (pct < 8) return "text-amber-400";
  return "text-rose-400";
}

function decouplingLabel(pct: number): string {
  if (pct < 5) return "Durable";
  if (pct < 8) return "Borderline";
  return "High drift";
}

function ifColor(v: number): string {
  if (v < 0.75) return "text-blue-400";
  if (v <= 0.85) return "text-amber-400";
  return "text-rose-400";
}

function viColor(v: number): string {
  if (v < 1.05) return "text-emerald-400";
  if (v <= 1.15) return "text-amber-400";
  return "text-rose-400";
}

function PerformanceSection({ computed }: { computed: ActivityComputedMetrics }) {
  const hasDecoupling = computed.decoupling_pct !== null;
  const hasEF = computed.efficiency_factor !== null;
  const hasTE = computed.garmin_aerobic_te !== null;
  const hasPower = computed.normalized_power_w !== null;
  const hasIF = computed.intensity_factor !== null;
  const hasVI = computed.variability_index !== null;

  if (!hasDecoupling && !hasEF && !hasTE && !hasPower) return null;

  return (
    <section className="mb-8">
      <SectionLabel>Performance</SectionLabel>
      <div className="grid grid-cols-3 gap-4">
        {/* Aerobic decoupling */}
        {hasDecoupling && (() => {
          const pct = computed.decoupling_pct!;
          return (
            <div className="flex flex-col gap-1">
              <span className="text-xs text-[#52525B] uppercase tracking-widest">Decoupling</span>
              <span className={`text-xl font-semibold tabular-nums ${decouplingColor(pct)}`}>
                {pct.toFixed(1)}%
              </span>
              <span className={`text-xs ${decouplingColor(pct)}`}>{decouplingLabel(pct)}</span>
            </div>
          );
        })()}

        {/* Efficiency factor */}
        {hasEF && (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-[#52525B] uppercase tracking-widest">EF</span>
            <span className="text-xl font-semibold tabular-nums">
              {computed.efficiency_factor!.toFixed(3)}
            </span>
            <span className="text-xs text-[#52525B]">speed/HR</span>
          </div>
        )}

        {/* Garmin Training Effect */}
        {hasTE && (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-[#52525B] uppercase tracking-widest">Training Effect</span>
            <span className="text-xl font-semibold tabular-nums">
              {computed.garmin_aerobic_te!.toFixed(1)}
            </span>
            <span className="text-xs text-[#52525B]">
              aerobic
              {computed.garmin_anaerobic_te !== null
                ? ` · ${computed.garmin_anaerobic_te.toFixed(1)} anaerobic`
                : ""}
            </span>
          </div>
        )}

        {/* Power metrics row — only if NP exists */}
        {hasPower && (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-[#52525B] uppercase tracking-widest">Norm. Power</span>
            <span className="text-xl font-semibold tabular-nums">
              {Math.round(computed.normalized_power_w!)} W
            </span>
          </div>
        )}

        {hasIF && (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-[#52525B] uppercase tracking-widest">Int. Factor</span>
            <span className={`text-xl font-semibold tabular-nums ${ifColor(computed.intensity_factor!)}`}>
              {computed.intensity_factor!.toFixed(2)}
            </span>
            <span className="text-xs text-[#52525B]">NP / FTP</span>
          </div>
        )}

        {hasVI && (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-[#52525B] uppercase tracking-widest">Variability</span>
            <span className={`text-xl font-semibold tabular-nums ${viColor(computed.variability_index!)}`}>
              {computed.variability_index!.toFixed(2)}
            </span>
            <span className="text-xs text-[#52525B]">pacing smoothness</span>
          </div>
        )}
      </div>
    </section>
  );
}

export default async function ActivityPage({ params }: Props) {
  const { id } = await params;
  const decodedId = decodeURIComponent(id);

  let activity: ActivityDetail;
  try {
    activity = await api.activity(decodedId);
  } catch {
    notFound();
  }

  const [analysis, impact, efforts, story, rideProfile] = await Promise.all([
    api.activityAnalysis(decodedId).catch((): ActivityAnalysis | null => null),
    api.activityImpact(decodedId).catch((): ActivityImpact | null => null),
    api.activityEfforts(decodedId).catch((): ActivityEffort[] => []),
    api.activityStory(decodedId).catch((): ActivityStory | null => null),
    api.activityProfile(decodedId).catch((): RideProfile | null => null),
  ]);

  const date = activity.date;
  const sport = sportOf(activity.activity_type);
  const sportColor = SPORT_COLORS[sport];
  const isTennis = (activity.activity_type ?? "").toLowerCase().includes("tennis");
  // Gym work: logged as strength, a stopwatch "timed activity", cardio… or linked to a gym session
  const at = (activity.activity_type ?? "").toLowerCase();
  const isGym = !isTennis && (/strength|stop_watch|fitness_equipment|indoor_cardio|hiit|pilates|yoga|^training$/.test(at)
    || activity.plan_session?.discipline === "other");
  const genericName = !activity.name || /^(timed activity|stopwatch|activity|other)$/i.test(activity.name);
  const title = isGym && activity.plan_session && genericName
    ? activity.plan_session.session_type.replace(/^Strength - /, "")
    : activity.name ?? activity.activity_type ?? "Activity";
  const typeLabel = isGym && /stop_watch|^training$|^other$/.test(at) ? "gym" : activityTypeLabel(activity.activity_type);
  const hasDistance = (activity.distance_meters ?? 0) > 50;
  // a tennis match / gym session is the whole session, not the seconds the GPS saw you move
  const time = usesElapsed(activity.activity_type)
    ? activity.duration_seconds
    : analysis?.moving_s || activity.moving_time_seconds || activity.duration_seconds;
  const splitsWithDistance = (activity.splits ?? []).filter((x) => (x.distance_m ?? 0) > 0);

  return (
    <main className="max-w-2xl mx-auto px-4 pb-20">
      {/* Back: to the day, or to the list to compare it with similar ones */}
      <div className="pt-6 mb-6 flex items-center justify-between gap-4">
        <Link href={`/day/${date}`} className="text-sm text-[#52525B] hover:text-[#A1A1AA] transition-colors">
          ← {new Date(`${date}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })}
        </Link>
        <Link href={`/activities?from=${encodeURIComponent(decodedId)}`}
              className="text-sm text-[#52525B] hover:text-[#A1A1AA] transition-colors">
          All activities →
        </Link>
      </div>

      {/* Hero: route banner, who/what/when, the headline numbers */}
      <ActivityHero
        icon={activityIcon(isGym ? "strength_training" : activity.activity_type)}
        title={<ActivityTitle id={activity.id} title={title} name={activity.name} renamedFrom={activity.renamed_from} />}
        typeLabel={typeLabel}
        color={sportColor}
        when={`${new Date(`${date}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}${
          activity.start_time ? ` · ${activity.start_time.slice(11, 16)}` : ""}`}
        source={activity.source}
        strava={!!activity.strava_id}
        route={collRoute(activity)}
        plan={activity.plan_session ? {
          label: `${activity.plan_session.session_type.replace(/^(Cycling|Running|Swimming|Strength) - /, "")} · week ${activity.plan_session.week_number}`,
          href: `/day/${date}`,
        } : null}
        stats={hasDistance ? [
          { label: "Distance", value: fmtDistance(activity.distance_meters) },
          { label: "Moving time", value: fmtDuration(time ?? null) },
          { label: sport === "ride" ? "Avg speed" : "Avg pace", value: fmtPace(analysis?.pace?.avg_mps ?? activity.avg_speed_mps ?? null, activity.activity_type) },
          { label: "Climbing", value: activity.elevation_gain_meters ? `↑ ${Math.round(activity.elevation_gain_meters)} m` : null },
        ] : [
          { label: "Duration", value: fmtDuration(time ?? null) },
          { label: "Avg HR", value: activity.avg_heart_rate ? `${activity.avg_heart_rate} bpm` : null },
          { label: "Max HR", value: activity.max_heart_rate ? `${activity.max_heart_rate} bpm` : null },
          { label: "Calories", value: activity.calories ? `${activity.calories} kcal` : null },
        ]}
        chips={[
          hasDistance && activity.calories ? `${activity.calories} kcal` : null,
          hasDistance && activity.avg_heart_rate ? `♥ ${activity.avg_heart_rate} bpm avg` : null,
          tssOf(activity) ? `${Math.round(tssOf(activity)!)} TSS` : null,
          activity.computed?.garmin_aerobic_te != null
            ? `Training effect ${activity.computed.garmin_aerobic_te.toFixed(1)}${activity.computed.garmin_anaerobic_te != null ? ` / ${activity.computed.garmin_anaerobic_te.toFixed(1)}` : ""}`
            : null,
          analysis?.temp_c ? `${analysis.temp_c.avg}°C` : null,
          analysis && analysis.elapsed_s - analysis.moving_s > 120 ? `${fmtDuration(analysis.elapsed_s)} elapsed` : null,
        ]}
        polyline={activity.polyline}
        newRoad={story?.explore?.new_lines}
        newKm={story?.explore?.new_km}
      >
        {impact?.strain && <StrainChip strain={impact.strain} />}
        {impact?.cols && impact.cols.length > 0 && <ColsChips cols={impact.cols} />}
      </ActivityHero>

      {/* Which bike (rides only) */}
      {sport === "ride" && <BikePicker activityId={decodedId} />}

      {/* Trainer rides: merge the trainer app's .fit (power, cadence, distance) into the watch recording */}
      {(activity.fit_import || (sport === "ride" && /indoor|virtual|trainer/.test(at))) && (
        <FitFileCard activityId={decodedId} date={activity.date} fit={activity.fit_import ?? null}
                     isTest={activity.plan_session
                       ? /^test.*ftp/i.test(activity.plan_session.session_type)
                       : /ftp|20\s*min/i.test(activity.name ?? "")}
                     sessionId={activity.plan_session?.id ?? null} />
      )}

      {/* Elevation coloured by gradient, with the cols, climbs and villages along it */}
      {rideProfile && <RideProfileCard ride={rideProfile} elevation={analysis?.elevation} />}

      {/* Achievements: plan streak, new road, villages */}
      {story && <HighlightsCard story={story} />}

      {/* Climbs in this ride (from its elevation) */}
      {impact?.climbs && impact.climbs.length > 0 && <ClimbsCard climbs={impact.climbs} />}

      {/* Plan link: offer the day's sessions when unlinked; show + undo when linked */}
      {activity.plan_session ? (
        <>
          <LinkedPlanBar sessionId={activity.plan_session.id} sessionType={activity.plan_session.session_type}
                         discipline={activity.plan_session.discipline} />
          <PlanMatchSuggestion activityId={decodedId} />
        </>
      ) : (
        <PlanLinkCard activityId={decodedId} date={activity.date} />
      )}

      {/* Gym: the workout as planned, how hard it felt, where HR landed */}
      {isGym && (
        <GymSessionCard plan={activity.plan_session}
                        activity={{ duration_seconds: activity.duration_seconds, moving_time_seconds: activity.moving_time_seconds,
                                    avg_heart_rate: activity.avg_heart_rate, max_heart_rate: activity.max_heart_rate, calories: activity.calories }} />
      )}

      {/* Planned vs actual — when this activity completed a scheduled session */}
      {activity.plan_session && !isGym && (
        <PlannedVsActual
          planSession={activity.plan_session}
          splits={activity.splits ?? []}
          intervals={analysis?.intervals}
          hrPlan={analysis?.hr?.plan}
          steps={analysis?.steps}
          power={analysis?.power ? { np: analysis.power.np, avg: analysis.power.avg, estimated: !!analysis.power.estimated } : null}
          activity={{
            duration_seconds: activity.duration_seconds,
            moving_time_seconds: activity.moving_time_seconds,
            avg_heart_rate: activity.avg_heart_rate,
            avg_speed_mps: activity.avg_speed_mps,
            activity_type: activity.activity_type,
          }}
        />
      )}

      {analysis?.blocks && analysis.blocks.length > 1 && <PowerBlocks blocks={analysis.blocks} />}

      {/* Training impact — load, fitness/fatigue/form, efficiency trend, race readiness */}
      {impact && <TrainingImpactCard impact={impact} sport={sport} />}

      {/* Best efforts inside this activity (🥇 PR / 🥈 / 🥉) and every time you've done this route */}
      {efforts.length > 0 && <BestEffortsCard efforts={efforts} sport={sport} />}
      {impact?.matched && <SameRouteCard m={impact.matched} sport={sport} />}

      {/* Metrics: heart rate → speed → power → elevation → cadence (falls back to plain charts without streams) */}
      {analysis ? (
        <ActivityAnalysisCards analysis={analysis} activityId={decodedId} />
      ) : !isGym && (
        <ActivityCharts activityId={decodedId} activityType={activity.activity_type} />
      )}

      {/* Wind over the completed route — head/tail/crosswind share, the last metric */}
      {activity.polyline && (
        <ActivityWind
          activityId={decodedId}
          isOutdoor={!/indoor|virtual|trainer|treadmill|swim|strength/i.test(activity.activity_type ?? "")}
        />
      )}


      {/* A ride of a Coll route: time by section, climbs and fuel against the route's plan */}
      {activity.polyline && (
        <div className="mb-8"><ActivityRouteReview activityId={decodedId} /></div>
      )}

      {/* Splits (only when they carry distance — gym laps don't) */}
      {splitsWithDistance.length > 0 && (
        <section className="mb-8">
          <SectionLabel>Splits</SectionLabel>
          <ActivitySplitsChart splits={activity.splits} activityType={activity.activity_type} />
        </section>
      )}

      {/* No detailed data (streams) for this activity: the essentials, plus why the charts are missing */}
      {!analysis && !isGym && (
        <section className="mb-8">
          <SectionLabel>Details</SectionLabel>
          <div className="bg-[#0D0D0F] border border-[#27272A] rounded-2xl p-4">
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
              <StatBlock label="Avg HR" value={activity.avg_heart_rate ? `${activity.avg_heart_rate} bpm` : null} />
              <StatBlock label="Max HR" value={activity.max_heart_rate ? `${activity.max_heart_rate} bpm` : null} />
              <StatBlock label="Power" value={activity.avg_power_watts ? `${activity.avg_power_watts} W` : null} />
              <StatBlock label="Calories" value={activity.calories ? `${activity.calories} kcal` : null} />
              <StatBlock label={activity.training_stress_score ? "Load" : "Load (heart rate)"}
                         value={tssOf(activity) ? `${Math.round(tssOf(activity)!)} TSS` : null} />
              <StatBlock label="Elapsed" value={activity.duration_seconds && activity.moving_time_seconds && activity.duration_seconds - activity.moving_time_seconds > 120 ? fmtDuration(activity.duration_seconds) : null} />
            </div>
            <p className="text-xs text-[#71717A] mt-4">
              Heart-rate zones, pace, power and elevation charts appear once this activity&apos;s second-by-second
              data has been synced from Garmin (done nightly for the last week).
            </p>
          </div>
          {activity.computed && <div className="mt-6"><PerformanceSection computed={activity.computed} /></div>}
        </section>
      )}

      {/* Segment efforts */}
      {activity.segment_efforts.length > 0 && (
        <section className="mb-8">
          <SectionLabel>Segments</SectionLabel>
          <div className="flex flex-col gap-2">
            {activity.segment_efforts.map((effort) => (
              <div
                key={effort.id}
                className="flex items-center gap-3 bg-[#18181B] border border-[#27272A] rounded-lg px-4 py-3"
              >
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-medium truncate">{effort.segment_name}</p>
                    {effort.is_personal_record && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-yellow-500/10 text-yellow-400 font-medium shrink-0">
                        PR
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-[#A1A1AA] mt-0.5">
                    {fmtDuration(effort.duration_seconds)}
                    {effort.segment_distance_meters
                      ? ` · ${fmtDistance(effort.segment_distance_meters)}`
                      : ""}
                    {effort.avg_heart_rate ? ` · ${effort.avg_heart_rate} bpm` : ""}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Tennis match / training */}
      {isTennis && (
        <section className="mb-8">
          <SectionLabel>Tennis journal</SectionLabel>
          <TennisSessionPanel activityId={decodedId} initial={activity.tennis ?? null} />
        </section>
      )}

      {/* Who it was with — feeds Plan → People */}
      <section className="mb-8">
        <SectionLabel>With</SectionLabel>
        <WithPicker activityId={decodedId} />
      </section>

      {/* Notes & rating */}
      <section className="mb-8">
        <SectionLabel>How it felt</SectionLabel>
        {activity.plan_session?.rpe_actual != null && (
          <p className="text-sm text-[#A1A1AA] mb-3">
            RPE <b className="text-[#FAFAFA]">{activity.plan_session.rpe_actual}</b>/10
            <span className="text-[#71717A]"> · saved with the {activity.plan_session.session_type.replace(/^(Cycling|Running|Swimming|Strength) - /, "")} session in your plan
              (change it in Planned vs actual) — notes below stay on this activity</span>
          </p>
        )}
        <ActivityNotes
          activityId={decodedId}
          initialNotes={activity.user_notes ?? null}
          initialRating={activity.user_rating ?? null}
        />
      </section>

      <RemoveActivity activityId={decodedId} name={activity.name ?? "this activity"} date={activity.date} />
    </main>
  );
}
