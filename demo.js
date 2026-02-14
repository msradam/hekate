/**
 * demo.js - Simple k6 test for Hekate demo
 *
 * Hits the public QuickPizza demo endpoint with realistic patterns.
 *
 * Usage:
 *   K6_WEB_DASHBOARD=true k6 run --out json=k6-output.json demo.js
 */

import http from "k6/http";
import { check, sleep } from "k6";
import { Rate, Trend } from "k6/metrics";

// Custom metrics for Hekate to query
const pizzaTime = new Trend("pizza_request_time");
const pizzaSuccess = new Rate("pizza_success_rate");

export const options = {
  scenarios: {
    demo: {
      executor: "externally-controlled",
      vus: 10,
      maxVUs: 100,
      duration: "30m",
    },
  },
  thresholds: {
    http_req_duration: ["p(95)<2000"],
  },
};

const BASE_URL = "https://quickpizza.grafana.com";

export default function () {
  // Hit the main page
  const res = http.get(BASE_URL, {
    tags: { operation: "homepage", journey: "browse" },
  });

  const success = check(res, {
    "status is 200": (r) => r.status === 200,
  });

  pizzaTime.add(res.timings.duration);
  pizzaSuccess.add(success ? 1 : 0);

  sleep(Math.random() * 2 + 1); // 1-3 seconds
}

export function setup() {
  console.log("=".repeat(60));
  console.log("Hekate Demo - QuickPizza Load Test");
  console.log("=".repeat(60));
  console.log("Target: " + BASE_URL);
  console.log("VUs: externally controlled (start: 10, max: 100)");
  console.log("");
  console.log("In another terminal, run: hekate");
  console.log("=".repeat(60));
}
