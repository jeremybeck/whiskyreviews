import { redirect } from "next/navigation";
import { auth } from "../../auth";
import { FingerprintGuide } from "../../components/fingerprint-guide";
import { guideReturn } from "../../lib/fingerprint-guide";

export default async function GuidePage({searchParams}:{searchParams:Promise<{from?:string|string[]}>}) {
  const session=await auth();
  if(!session?.user)redirect("/sign-in");
  return <FingerprintGuide returnTo={guideReturn((await searchParams).from)} />;
}
