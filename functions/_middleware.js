// Sends visitors and crawlers on the Cloudflare address to the real domain.
// Exact host only: per-deploy previews (<hash>.dream-girls.pages.dev) keep working.
const OLD_HOST = "dream-girls.pages.dev";
const NEW_ORIGIN = "https://dreamgirlsstripclub.com";

export function onRequest({ request, next }) {
  const url = new URL(request.url);
  if (url.hostname !== OLD_HOST) return next();
  // Clean URLs, so /about.html reaches /about in a single hop.
  const path = url.pathname.replace(/\/index(\.html)?$/, "/").replace(/\.html$/, "");
  return Response.redirect(NEW_ORIGIN + path + url.search, 301);
}
