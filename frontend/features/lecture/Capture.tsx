"use client";
import { CaptureView } from "./CaptureView";
import { useCaptureViewModel, type CaptureProps } from "./useCaptureViewModel";
export default function Capture(props: CaptureProps) {
  const vm = useCaptureViewModel(props);
  return <CaptureView vm={vm} />;
}
