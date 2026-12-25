import { Irrigations } from "@/features/irrigations";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <Irrigations fieldId={(await params).id} />;
}
