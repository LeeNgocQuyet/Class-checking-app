"use client";
import { ReviewView } from "./ReviewView";
import { useReviewViewModel, type ReviewProps } from "./useReviewViewModel";
export default function Review(props: ReviewProps) {
  const vm = useReviewViewModel(props);
  return <ReviewView vm={vm} />;
}
