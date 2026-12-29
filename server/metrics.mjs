/**
 * Metrics: the four numbers an operator actually asks for, in Prometheus text format.
 *
 *   loomspire_planner_requests_total{route,method,status}
 *   loomspire_planner_request_duration_seconds{route}          (summary: sum + count)
 *   loomspire_planner_rate_limited_total
 *   loomspire_planner_upstream_up / _model_present             (gauges, 0/1/-1 unknown)
 *   loomspire_planner_info{version,model}
 *
 * No dependency, no background exporter, no cardinality explosion: routes are a fixed set and
 * statuses are HTTP codes, so the series count is bounded by construction. IPs, request ids and
 * garments are deliberately *not* labels.
 */

const ROUTES = new Set(["/plan", "/health", "/healthz", "/readyz", "/metrics", "/"]);

export function createMetrics({ version = "", model = "" } = {}) {
  const counters = new Map();
  const durations = new Map();
  const gauges = { upstream_up: -1, model_present: -1, rate_limited_total: 0 };

  const bump = (key, by = 1) => counters.set(key, (counters.get(key) || 0) + by);

  return {
    /** Requests are counted by the route *pattern*, never by the raw path. */
    observeRequest({ route, method, status, ms }) {
      const bucket = ROUTES.has(route) ? route : "other";
      bump(`requests_total{route="${bucket}",method="${method}",status="${status}"}`);
      const d = durations.get(bucket) || { sum: 0, count: 0 };
      d.sum += ms;
      d.count += 1;
      durations.set(bucket, d);
    },
    rateLimited() {
      gauges.rate_limited_total += 1;
    },
    setUpstream({ up, modelPresent }) {
      gauges.upstream_up = up ? 1 : 0;
      gauges.model_present = modelPresent === null ? -1 : modelPresent ? 1 : 0;
    },
    render() {
      const lines = [];
      lines.push("# HELP loomspire_planner_info Build information.");
      lines.push("# TYPE loomspire_planner_info gauge");
      lines.push(`loomspire_planner_info{version="${version}",model="${model}"} 1`);
      lines.push("# HELP loomspire_planner_requests_total Requests served, by route, method and status.");
      lines.push("# TYPE loomspire_planner_requests_total counter");
      for (const [key, value] of [...counters.entries()].sort()) lines.push(`loomspire_planner_${key} ${value}`);
      lines.push("# HELP loomspire_planner_request_duration_seconds Request duration, sum and count.");
      lines.push("# TYPE loomspire_planner_request_duration_seconds summary");
      for (const [route, d] of [...durations.entries()].sort()) {
        lines.push(`loomspire_planner_request_duration_seconds_sum{route="${route}"} ${(d.sum / 1000).toFixed(3)}`);
        lines.push(`loomspire_planner_request_duration_seconds_count{route="${route}"} ${d.count}`);
      }
      lines.push("# HELP loomspire_planner_rate_limited_total Requests refused by the rate limiter.");
      lines.push("# TYPE loomspire_planner_rate_limited_total counter");
      lines.push(`loomspire_planner_rate_limited_total ${gauges.rate_limited_total}`);
      lines.push("# HELP loomspire_planner_upstream_up 1 reachable, 0 not, -1 not probed yet.");
      lines.push("# TYPE loomspire_planner_upstream_up gauge");
      lines.push(`loomspire_planner_upstream_up ${gauges.upstream_up}`);
      lines.push("# HELP loomspire_planner_model_present 1 present, 0 missing, -1 unknown.");
      lines.push("# TYPE loomspire_planner_model_present gauge");
      lines.push(`loomspire_planner_model_present ${gauges.model_present}`);
      return `${lines.join("\n")}\n`;
    },
  };
}
