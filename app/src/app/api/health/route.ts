import { getCatalogStatus, catalogHealthResponse } from "../../../lib/catalog-status";

export async function GET() {
  return catalogHealthResponse(await getCatalogStatus());
}
