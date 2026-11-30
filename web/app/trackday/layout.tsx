import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Track Day Analysis · F1 Telemetry Hub',
  description: 'Upload your track day GPS file (RaceChrono, AiM, VBOX, Garmin, GoPro, GPX, NMEA, CSV) and get every lap, your ideal lap and where you lose time in each corner. Read in your browser; nothing is uploaded.',
}

export default function TrackdayLayout({ children }: { children: React.ReactNode }) {
  return children
}
