import { TrainingPage } from "../../../features/training/TrainingPage";
import { TeachingAssignments } from "../../../features/training/TeachingAssignments";

// ?term= picks the term (links in the office's notifications carry it); without it the API chooses.
export default async function TrainingAssignmentsPage({ searchParams }: { searchParams: Promise<{ [key: string]: string | string[] | undefined }> }) {
  const { term } = await searchParams;
  return (
    <TrainingPage activeNav="trainingAssignments" eyebrow="Trưởng bộ môn" title="Phân công giảng dạy" feature="training.office"
      description="Chọn giảng viên của bộ môn cho từng lớp học phần; xem lịch bận và số tiết trong kỳ của từng người.">
      <TeachingAssignments termId={typeof term === "string" && term ? term : undefined} />
    </TrainingPage>
  );
}
