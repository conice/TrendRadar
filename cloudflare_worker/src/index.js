/**
 * Cloudflare Cron Worker (100% Free Tier: <1ms CPU, 1 subrequest).
 * Fires with exact 30-minute precision and dispatches GitHub Actions `crawler.yml`
 * to eliminate GitHub Actions native schedule drift/drops.
 *
 * Required Worker secret (set via `npx wrangler secret put GH_PAT`):
 *   GH_PAT — GitHub Fine-Grained PAT with Actions: Read and write on conice/TrendRadar
 */
async function dispatchCrawlerWorkflow(env) {
  const owner = env.GH_OWNER || "conice";
  const repo = env.GH_REPO || "TrendRadar";
  const workflow = env.GH_WORKFLOW || "crawler.yml";
  const ref = env.GH_REF || "master";

  if (!env.GH_PAT) {
    return { ok: false, status: 500, error: "Missing GH_PAT secret" };
  }

  const url = `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflow}/dispatches`;
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "Accept": "application/vnd.github+json",
      "Authorization": `Bearer ${env.GH_PAT}`,
      "User-Agent": "trendradar-cloudflare-cron/1.0",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref }),
  });

  return {
    ok: resp.status === 204 || resp.ok,
    status: resp.status,
    triggered_at: new Date().toISOString(),
  };
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(
      dispatchCrawlerWorkflow(env).then(res => {
        console.log("[trendradar-cron]", JSON.stringify(res));
      })
    );
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      return Response.json({
        service: "trendradar-cron",
        ok: true,
        has_pat: Boolean(env.GH_PAT),
        schedule: "*/30 * * * *",
      });
    }
    return new Response("trendradar-cron worker is active. Use /health to inspect status.", {
      status: 200,
      headers: { "content-type": "text/plain; charset=utf-8" },
    });
  },
};
