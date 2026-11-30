// Track day telemetry: shared types. Everything here runs in the browser (phase 0: the rider's file never leaves
// the device) and in Deno/Node for the server side ingest of later phases.

/** One GPS fix. t: seconds since the first fix of the file. v: ground speed in m/s when the source logged it. */
export type Fix = { t: number; lat: number; lon: number; alt?: number; v?: number; sats?: number; dop?: number }

/** What a parser returns: the fixes plus what we learned about the file. */
export type Parsed = {
  fixes: Fix[]
  /** Human name of the detected format, e.g. "RaceChrono CSV", "GoPro MP4 (GPS9)". */
  format: string
  device?: string
  /** Wall clock time of the first fix when the file carries one. */
  startTime?: Date
  /** True when speed came from the logger (Doppler or ECU), false when we derived it from positions. */
  speedFromFile: boolean
  /** Things the rider should know about this file (unit guesses, dropped samples, missing timestamps). */
  notes: string[]
}

export class ParseError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'ParseError'
  }
}

/** The formats we read, for the upload panel and the docs. Keep in step with parse.ts. */
export const SUPPORTED_FORMATS: { name: string; ext: string[]; from: string }[] = [
  { name: 'RaceChrono CSV (v2 and v3)', ext: ['.csv'], from: 'RaceChrono Pro: Export, CSV' },
  { name: 'AiM Race Studio CSV', ext: ['.csv'], from: 'Solo 2, Solo 2 DL, MyChron, XLog: Race Studio, export CSV' },
  { name: 'VBOX .vbo', ext: ['.vbo'], from: 'Racelogic VBOX loggers, RaceChrono VBO export, Circuit Tools' },
  { name: 'Garmin FIT', ext: ['.fit'], from: 'Garmin watches and bike computers, Garmin Catalyst exports' },
  { name: 'GPX', ext: ['.gpx'], from: 'Phone tracking apps, Strava, Garmin Connect and most lap timer apps' },
  { name: 'TCX', ext: ['.tcx'], from: 'Garmin Connect and older Garmin devices' },
  { name: 'KML with time', ext: ['.kml'], from: 'Google Earth tracks that carry timestamps (gx:Track)' },
  { name: 'NMEA 0183', ext: ['.nmea', '.nma', '.log', '.txt'], from: 'Raw GPS receivers and loggers, RaceChrono NMEA export' },
  { name: 'GoPro MP4 with GPS', ext: ['.mp4', '.mov', '.lrv'], from: 'GoPro HERO5 to HERO10 (GPS5) and HERO11, HERO13 (GPS9). The video stays on your device.' },
  { name: 'Generic CSV', ext: ['.csv', '.txt', '.tsv'], from: 'Any export with time, latitude and longitude columns, comma, semicolon or tab separated' },
]
