#include "router_ping.h"
#include <algorithm>
#include "lwip/ip_addr.h"
#include "ping/ping_sock.h"

namespace {
const uint32_t MAX_PINGS = 64;

struct PingCtx {
  float rtt[MAX_PINGS];
  uint32_t n = 0;
  SemaphoreHandle_t done;
};

void onSuccess(esp_ping_handle_t hdl, void *args) {
  PingCtx *ctx = static_cast<PingCtx *>(args);
  uint32_t ms = 0;
  esp_ping_get_profile(hdl, ESP_PING_PROF_TIMEGAP, &ms, sizeof(ms));
  if (ctx->n < MAX_PINGS) ctx->rtt[ctx->n++] = ms;
}

void onTimeout(esp_ping_handle_t, void *) {}

void onEnd(esp_ping_handle_t, void *args) { xSemaphoreGive(static_cast<PingCtx *>(args)->done); }
}  // namespace

PingResult router_ping(IPAddress target, uint32_t ntx, uint32_t intervalMs, uint32_t timeoutMs) {
  PingResult r{};
  r.ntx = min(ntx, MAX_PINGS);
  r.mean = r.median = r.min = r.max = r.jitter = NAN;

  static PingCtx ctx;   // static: the ping task may outlive a timed-out wait below
  ctx.n = 0;
  if (!ctx.done) ctx.done = xSemaphoreCreateBinary();
  xSemaphoreTake(ctx.done, 0);

  esp_ping_config_t cfg = ESP_PING_DEFAULT_CONFIG();
  IP_ADDR4(&cfg.target_addr, target[0], target[1], target[2], target[3]);
  cfg.count = r.ntx;
  cfg.interval_ms = intervalMs;
  cfg.timeout_ms = timeoutMs;
  cfg.data_size = 56;   // 64-byte ICMP packet, like the UDP test
  esp_ping_callbacks_t cbs = {};
  cbs.cb_args = &ctx;
  cbs.on_ping_success = onSuccess;
  cbs.on_ping_timeout = onTimeout;
  cbs.on_ping_end = onEnd;

  esp_ping_handle_t hdl;
  if (esp_ping_new_session(&cfg, &cbs, &hdl) != ESP_OK) {
    r.nrx = 0;
    r.lossPct = 100;
    return r;
  }
  esp_ping_start(hdl);
  xSemaphoreTake(ctx.done, pdMS_TO_TICKS(r.ntx * (intervalMs + timeoutMs) + 2000));
  esp_ping_stop(hdl);
  esp_ping_delete_session(hdl);

  r.nrx = ctx.n;
  r.lossPct = (r.ntx - r.nrx) * 100.0f / r.ntx;
  if (r.nrx) {
    std::sort(ctx.rtt, ctx.rtt + r.nrx);
    double sum = 0, sumSq = 0;
    for (uint32_t i = 0; i < r.nrx; i++) {
      sum += ctx.rtt[i];
      sumSq += (double)ctx.rtt[i] * ctx.rtt[i];
    }
    r.mean = sum / r.nrx;
    r.median = r.nrx % 2 ? ctx.rtt[r.nrx / 2] : (ctx.rtt[r.nrx / 2 - 1] + ctx.rtt[r.nrx / 2]) / 2;
    r.min = ctx.rtt[0];
    r.max = ctx.rtt[r.nrx - 1];
    r.jitter = r.nrx > 1 ? sqrt(max(0.0, (sumSq - sum * sum / r.nrx) / (r.nrx - 1))) : 0;
  }
  return r;
}
