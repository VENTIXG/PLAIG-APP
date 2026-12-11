// The build the server is running, for the update notice (components/Pwa.tsx). Public and anonymous: it returns
// only an opaque build tag (a hash), never the version or any configuration.
export const dynamic = "force-dynamic";

export function GET() {
  return Response.json({ build: process.env.NEXT_PUBLIC_AG_BUILD ?? "" }, { headers: { "Cache-Control": "no-store" } });
}
