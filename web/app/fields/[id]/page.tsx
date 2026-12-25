import { FieldPage } from "@/features/field-page";

type Props = {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ check?: string }>;
};

export default async function Page({ params, searchParams }: Props) {
  const { id } = await params;
  return <FieldPage key={id} id={id} checkNow={(await searchParams).check === "1"} />;
}
