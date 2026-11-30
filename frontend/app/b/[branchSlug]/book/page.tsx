import CustomerBookingPage from "@/app/book/page";

export default function BranchBookingPage({
  params,
}: {
  params: { branchSlug: string };
}) {
  return <CustomerBookingPage />;
}
