import React from "react";

interface IconProps {
  size?: number;
  className?: string;
}

const base = (size = 15) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.65,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
});

const baseCurve = (size = 16) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
});

export const IconLogo: React.FC<IconProps> = ({ size = 20, className }) => (
  <svg width={size} height={size} viewBox="0 0 1024 1024" fill="none" className={className}>
    <defs>
      <rect id="kr-hdr-clip-moat" x="260" y="180" width="144" height="144" rx="20" transform="rotate(-36 332 252)" />
      <path id="kr-hdr-crown" d="M 368,236 C 424,186 520,174 606,204 C 676,228 724,296 724,384 C 724,414 714,442 702,462 C 706,422 706,374 690,330 C 694,378 678,426 636,456 C 652,410 652,356 636,308 C 624,358 600,398 568,424 C 584,382 590,336 582,298 C 562,348 548,408 544,462 C 542,494 550,518 558,536 C 534,514 516,482 508,442 C 504,492 514,544 532,598 C 494,568 476,522 472,466 C 454,484 426,530 400,564 C 392,532 372,508 352,466 C 322,404 316,328 346,268 Z" />
      <path id="kr-hdr-tail" d="M 362,250 C 312,218 248,246 212,312 C 154,418 124,548 152,654 C 182,764 286,826 398,858 C 450,872 478,898 478,934 C 522,884 526,808 478,746 C 428,680 342,646 286,568 C 242,504 246,410 296,334 C 318,300 344,284 366,274 Z" />
      <path id="kr-hdr-tail-cut" d="M 276,304 C 216,392 182,520 216,624 C 250,726 346,774 446,818 C 374,764 290,708 256,616 C 222,526 242,412 292,322 Z" />
      <path id="kr-hdr-band-moat" d="M 606,188 C 546,158 472,188 440,258 C 424,292 416,334 412,378 L 488,386 C 494,340 504,302 522,274 C 544,238 576,222 614,222 Z" />
      <path id="kr-hdr-mic" d="M 476,494 C 508,532 548,554 592,566" />
      <mask id="kr-hdr-clip-back-m" maskUnits="userSpaceOnUse" x="0" y="0" width="1024" height="1024">
        <rect x="0" y="0" width="1024" height="1024" fill="#ffffff" />
        <rect x="388" y="170" width="42" height="42" rx="5" transform="rotate(-36 409 191)" fill="#000000" />
        <use href="#kr-hdr-clip-moat" fill="#000000" />
        <use href="#kr-hdr-crown" fill="#000000" />
      </mask>
      <mask id="kr-hdr-clip-front-m" maskUnits="userSpaceOnUse" x="0" y="0" width="1024" height="1024">
        <rect x="0" y="0" width="1024" height="1024" fill="#ffffff" />
        <rect x="300" y="220" width="64" height="64" rx="6" transform="rotate(-36 332 252)" fill="#000000" />
      </mask>
      <mask id="kr-hdr-hair-m" maskUnits="userSpaceOnUse" x="0" y="0" width="1024" height="1024">
        <rect x="0" y="0" width="1024" height="1024" fill="#ffffff" />
        <use href="#kr-hdr-tail-cut" fill="#000000" />
        <use href="#kr-hdr-band-moat" fill="#000000" />
        <circle cx="438" cy="446" r="92" fill="#000000" />
        <use href="#kr-hdr-clip-moat" fill="#000000" />
      </mask>
      <mask id="kr-hdr-face-m" maskUnits="userSpaceOnUse" x="0" y="0" width="1024" height="1024">
        <rect x="0" y="0" width="1024" height="1024" fill="#ffffff" />
        <use href="#kr-hdr-crown" fill="#000000" />
        <use href="#kr-hdr-tail" fill="#000000" />
        <circle cx="438" cy="446" r="92" fill="#000000" />
        <use href="#kr-hdr-mic" stroke="#000000" strokeWidth="30" strokeLinecap="round" fill="none" />
        <rect x="574" y="546" width="54" height="38" rx="18" transform="rotate(15 601 565)" fill="#000000" />
      </mask>
      <mask id="kr-hdr-ear-m" maskUnits="userSpaceOnUse" x="0" y="0" width="1024" height="1024">
        <rect x="0" y="0" width="1024" height="1024" fill="#ffffff" />
        <circle cx="438" cy="446" r="37" fill="#000000" />
      </mask>
    </defs>
    <path d="M 480,74 A 438,438 0 0 1 924,412" stroke="#39C5BB" strokeWidth="26" strokeLinecap="round" />
    <path d="M 548,948 A 438,438 0 0 1 132,292" stroke="#39C5BB" strokeWidth="26" strokeLinecap="round" />
    <g transform="translate(512 512) scale(0.9) translate(-500 -534)">
      <rect x="368" y="150" width="82" height="82" rx="11" transform="rotate(-36 409 191)" fill="#E12885" mask="url(#kr-hdr-clip-back-m)" />
      <path d="M 636,318 C 658,366 664,412 660,444 C 668,464 686,484 694,494 C 696,498 692,504 684,508 C 674,513 672,516 674,524 C 676,530 668,534 668,538 C 672,544 670,552 660,558 C 656,574 648,596 628,604 C 606,612 580,602 560,602 C 540,602 528,626 526,658 C 524,686 534,710 554,728 C 514,722 480,694 468,650 C 456,606 460,554 474,496 L 488,434 L 544,334 Z" fill="#2C3B57" mask="url(#kr-hdr-face-m)" />
      <g fill="#39C5BB" mask="url(#kr-hdr-hair-m)">
        <use href="#kr-hdr-crown" />
        <use href="#kr-hdr-tail" />
      </g>
      <path d="M 718,292 C 796,336 854,394 850,466 C 848,504 828,538 798,562 C 810,518 814,474 798,428 C 782,384 748,350 716,326 Z" fill="#39C5BB" />
      <rect x="276" y="196" width="112" height="112" rx="14" transform="rotate(-36 332 252)" fill="#E12885" mask="url(#kr-hdr-clip-front-m)" />
      <path d="M 594,198 C 544,174 484,198 454,264 C 440,294 432,334 428,370 L 474,376 C 480,334 490,296 508,266 C 530,228 564,212 598,214 Z" fill="#2C3B57" />
      <circle cx="438" cy="446" r="76" fill="#2C3B57" />
      <circle cx="438" cy="446" r="53" fill="#E12885" mask="url(#kr-hdr-ear-m)" />
      <circle cx="438" cy="446" r="27" fill="#6CE5DC" />
      <use href="#kr-hdr-mic" stroke="#39C5BB" strokeWidth="14" strokeLinecap="round" />
      <rect x="582" y="554" width="38" height="22" rx="11" transform="rotate(15 601 565)" fill="#E12885" />
      <rect x="566" y="756" width="84" height="36" rx="14" fill="#39C5BB" />
      <rect x="638" y="686" width="100" height="36" rx="14" fill="#6CE5DC" />
      <rect x="722" y="616" width="90" height="36" rx="14" fill="#39C5BB" />
      <path d="M 584,774 C 638,774 636,704 688,704 C 736,704 734,634 794,634" stroke="#E12885" strokeWidth="16" strokeLinecap="round" />
    </g>
  </svg>
);

export const IconImport: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 3v12" />
    <path d="m7.5 10.5 4.5 4.5 4.5-4.5" />
    <path d="M4.5 17v2a1.8 1.8 0 0 0 1.8 1.8h11.4a1.8 1.8 0 0 0 1.8-1.8v-2" />
  </svg>
);

export const IconExport: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 15V3" />
    <path d="m7.5 7.5 4.5-4.5 4.5 4.5" />
    <path d="M4.5 17v2a1.8 1.8 0 0 0 1.8 1.8h11.4a1.8 1.8 0 0 0 1.8-1.8v-2" />
  </svg>
);

export const IconSavePatch: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 3 5 6v6c0 4.5 3 7.8 7 9 4-1.2 7-4.5 7-9V6l-7-3Z" />
    <path d="m9.2 12.2 2 2 3.8-4.2" />
  </svg>
);

export const IconSaveDisk: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M5 4h11l3 3v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Z" />
    <path d="M8 4v5h7V4" />
    <rect x="8" y="13" width="8" height="7" rx="0.5" />
  </svg>
);

export const IconClipboard: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="9" y="9" width="11" height="11" rx="2" />
    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
  </svg>
);

export const IconCheck: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="m5 12.5 4.5 4.5L19 7.5" />
  </svg>
);

export const IconUndo: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M9 7H4v5" />
    <path d="M4 12a8 8 0 1 1 2.4 5.7" />
  </svg>
);

export const IconRedo: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M15 7h5v5" />
    <path d="M20 12a8 8 0 1 0-2.4 5.7" />
  </svg>
);

export const IconPlay: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <polygon points="7 5 19 12 7 19 7 5" fill="currentColor" stroke="none" />
  </svg>
);

export const IconStop: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor" stroke="none" />
  </svg>
);

export const IconLoop: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="m17 2 4 4-4 4" />
    <path d="M3 11V9a3 3 0 0 1 3-3h15" />
    <path d="m7 22-4-4 4-4" />
    <path d="M21 13v2a3 3 0 0 1-3 3H3" />
  </svg>
);

export const IconMetronome: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M6 20h12L14.5 4h-5L6 20Z" />
    <path d="M12 16 17.5 7.5" />
    <circle cx="15.5" cy="10.5" r="1.2" fill="currentColor" />
  </svg>
);

export const IconPointer: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M5.5 4l5.8 15.5 2.2-5.5 5.8-2.2L5.5 4Z" />
  </svg>
);

export const IconScissors: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="6.5" cy="7.5" r="2.4" />
    <circle cx="6.5" cy="16.5" r="2.4" />
    <path d="M8.8 9.2 19 17.5" />
    <path d="M8.8 14.8 19 6.5" />
  </svg>
);

export const IconGlue: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="3" y="8.5" width="7" height="7" rx="1.6" />
    <rect x="14" y="8.5" width="7" height="7" rx="1.6" />
    <path d="M10 12h4" />
    <path d="M8.5 6.5C10.5 4.8 13.5 4.8 15.5 6.5" />
  </svg>
);

export const IconMergeDown: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="4" y="3" width="16" height="4.5" rx="1.4" />
    <path d="M12 7.5v6.4" />
    <path d="m9.1 11.3 2.9 2.9 2.9-2.9" />
    <rect x="4" y="16.5" width="16" height="4.5" rx="1.4" />
  </svg>
);

export const IconPen: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="m14.5 5.5 4 4L8.5 19.5H4.5v-4l10-10Z" />
    <path d="m12.5 7.5 4 4" />
  </svg>
);

export const IconSlotSlice: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="3.5" y="5" width="6.5" height="14" rx="1.8" />
    <rect x="14" y="5" width="6.5" height="14" rx="1.8" />
    <path d="M12 3v18" strokeDasharray="2 2.5" />
  </svg>
);

export const IconVelocity: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M5 19v-6" />
    <path d="M10 19V8" />
    <path d="M15 19v-9" />
    <path d="M20 19V5" />
    <circle cx="5" cy="12" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="10" cy="7" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="15" cy="9" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="20" cy="4.5" r="1.2" fill="currentColor" stroke="none" />
  </svg>
);

export const IconSliders: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4 7h16" />
    <path d="M4 12h16" />
    <path d="M4 17h16" />
    <circle cx="9" cy="7" r="2" fill="#0c0f14" />
    <circle cx="15" cy="12" r="2" fill="#0c0f14" />
    <circle cx="11" cy="17" r="2" fill="#0c0f14" />
  </svg>
);

export const IconSidebar: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="3.5" y="4.5" width="17" height="15" rx="2.5" />
    <path d="M14.5 4.5v15" />
  </svg>
);

export const IconAutoStructure: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="3.5" y="4.5" width="17" height="4" rx="1.2" />
    <rect x="3.5" y="11" width="7.5" height="3.5" rx="1" />
    <rect x="13" y="11" width="7.5" height="3.5" rx="1" />
    <rect x="3.5" y="16.5" width="11" height="3.5" rx="1" />
  </svg>
);

export const IconBulkPour: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4 6h10" />
    <path d="M4 10h10" />
    <path d="M4 14h7" />
    <path d="M17 9v10" />
    <path d="m13.5 15.5 3.5 3.5 3.5-3.5" />
  </svg>
);

export const IconPlus: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 5v14M5 12h14" />
  </svg>
);

export const IconTrash: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4 7h16" />
    <path d="M9 7V4h6v3" />
    <path d="M6.5 7 7.5 20h9l1-13" />
  </svg>
);

export const IconMagnet: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M6 4v8a6 6 0 0 0 12 0V4" />
    <path d="M6 8h3.5" />
    <path d="M14.5 8H18" />
  </svg>
);

export const IconPhoneme: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M8 5H5v14h3" />
    <path d="M16 5h3v14h-3" />
    <circle cx="12" cy="12" r="2.2" />
  </svg>
);

export const IconLock: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="5" y="11" width="14" height="9" rx="2" />
    <path d="M8 11V8a4 4 0 0 1 8 0v3" />
  </svg>
);

export const IconSpark: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 3l2.2 6.8L21 12l-6.8 2.2L12 21l-2.2-6.8L3 12l6.8-2.2L12 3Z" />
  </svg>
);

export const IconZoomIn: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="m16 16 4 4" />
    <path d="M11 8v6M8 11h6" />
  </svg>
);

export const IconZoomOut: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="m16 16 4 4" />
    <path d="M8 11h6" />
  </svg>
);

export const IconSpotlight: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 3v2M12 19v2M3 12h2M19 12h2" />
  </svg>
);

export const IconWinMin: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M5 12h14" />
  </svg>
);

export const IconWinMax: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="5.5" y="5.5" width="13" height="13" rx="2" />
  </svg>
);

export const IconWinClose: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M6 6l12 12M18 6 6 18" />
  </svg>
);

export const IconSettings: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z" />
  </svg>
);

export const IconVoiceWave: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4 12v1" />
    <path d="M8 8v8" />
    <path d="M12 4v16" />
    <path d="M16 7v10" />
    <path d="M20 11v2" />
  </svg>
);

export const IconExternalLaunch: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M14 4h6v6" />
    <path d="M10 14 20 4" />
    <path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5" />
  </svg>
);

export const IconRangeLock: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4 5v14" />
    <path d="M20 5v14" />
    <path d="M7.5 12h9" />
    <path d="M10 9.5 7.5 12 10 14.5" />
    <path d="M14 9.5 16.5 12 14 14.5" />
  </svg>
);

export const IconRefresh: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M20 12a8 8 0 1 1-2.34-5.66L20 8.5" />
    <path d="M20 4v4.5h-4.5" />
  </svg>
);

export const IconDownload: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 4v11" />
    <path d="m7.5 10.5 4.5 4.5 4.5-4.5" />
    <path d="M4 19h16" />
  </svg>
);

export const IconGrip: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" className={className}>
    <circle cx="9" cy="6" r="1.6" />
    <circle cx="15" cy="6" r="1.6" />
    <circle cx="9" cy="12" r="1.6" />
    <circle cx="15" cy="12" r="1.6" />
    <circle cx="9" cy="18" r="1.6" />
    <circle cx="15" cy="18" r="1.6" />
  </svg>
);

export const IconDuplicate: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="8" y="8" width="12" height="12" rx="2" />
    <path d="M4 16V6a2 2 0 0 1 2-2h10" />
  </svg>
);

export const IconChevron: React.FC<IconProps & { collapsed?: boolean }> = ({
  size = 13,
  collapsed = false,
  className,
}) => (
  <svg
    {...base(size)}
    className={className}
    style={{ transform: collapsed ? "rotate(-90deg)" : "rotate(0deg)", transition: "transform 130ms ease" }}
  >
    <path d="m7 10 5 5 5-5" />
  </svg>
);

export const IconChevronDown: React.FC<IconProps> = ({ size = 12, className }) => (
  <svg {...base(size)} className={className}>
    <path d="m6.5 9.5 5.5 5.5 5.5-5.5" />
  </svg>
);

export const IconAudioTrack: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M9 18V6l11-2v12" />
    <circle cx="6.5" cy="18" r="2.5" />
    <circle cx="17.5" cy="16" r="2.5" />
  </svg>
);

export const IconFolder: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z" />
  </svg>
);

export const IconTracks: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="3.5" y="4.5" width="17" height="3.8" rx="1.2" />
    <rect x="3.5" y="10.1" width="17" height="3.8" rx="1.2" />
    <rect x="3.5" y="15.7" width="17" height="3.8" rx="1.2" />
  </svg>
);

export const IconEye: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z" />
    <circle cx="12" cy="12" r="2.6" />
  </svg>
);

export const IconEyeOff: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4 4l16 16" />
    <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
    <path d="M6.2 6.6C4 8.2 2.5 12 2.5 12s3.5 6 9.5 6c1.9 0 3.6-.5 5-1.3" />
    <path d="M14.2 6.3A10.2 10.2 0 0 1 21.5 12s-1.1 2-3.2 3.7" />
  </svg>
);

export const IconNewFile: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M14 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.5L14 3.5Z" />
    <path d="M14 3.5V8.5h5" />
    <path d="M12 11.5v5M9.5 14h5" />
  </svg>
);

export const IconNotebook: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M6.5 4h11a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" />
    <path d="M8.5 4v16" />
    <path d="M11.5 9h5" />
    <path d="M11.5 12.5h5" />
    <path d="M11.5 16h3" />
  </svg>
);

export const IconAlignLeft: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M5 5v14" />
    <path d="M19 12H9" />
    <path d="m13 8-4 4 4 4" />
  </svg>
);

export const IconAlignRight: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M19 5v14" />
    <path d="M5 12h10" />
    <path d="m11 8 4 4-4 4" />
  </svg>
);

export const IconSnapPlayhead: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 3.5v17" />
    <polygon points="9,3.5 15,3.5 12,7" fill="currentColor" stroke="none" />
    <path d="M3.5 12.5h5.5" />
    <path d="m6.8 10 2.4 2.5-2.4 2.5" />
    <path d="M20.5 12.5H15" />
    <path d="m17.2 10-2.4 2.5 2.4 2.5" />
  </svg>
);

export const IconVolumeMute: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M11 5 6.5 9H3.5v6h3L11 19V5Z" />
    <path d="m15.5 9.5 5 5" />
    <path d="m20.5 9.5-5 5" />
  </svg>
);

export const IconWaveform: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M2.5 12h2" />
    <path d="M6.5 9v6" />
    <path d="M10 5v14" />
    <path d="M14 7v10" />
    <path d="M17.5 9.5v5" />
    <path d="M20.5 12h1" />
  </svg>
);

export const IconOffset: React.FC<IconProps> = ({ size = 12, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4 12h16" />
    <path d="M7.5 8.5 4 12l3.5 3.5" />
    <path d="M16.5 8.5 20 12l-3.5 3.5" />
  </svg>
);

export const IconReplace: React.FC<IconProps> = ({ size = 12, className }) => (
  <svg {...base(size)} className={className}>
    <path d="m16.5 3.5 3.5 3.5-3.5 3.5" />
    <path d="M4 11V9.5A2.5 2.5 0 0 1 6.5 7H20" />
    <path d="m7.5 20.5-3.5-3.5 3.5-3.5" />
    <path d="M20 13v1.5a2.5 2.5 0 0 1-2.5 2.5H4" />
  </svg>
);

export const IconPitchPen: React.FC<IconProps> = ({ size = 16, className }) => (
  <svg {...baseCurve(size)} className={className}>
    <path d="M3.5 18.8c2.2 0 3.1-4.1 5.4-4.1 1.7 0 2.5 2.2 4.3 2.2 1.4 0 2.4-.8 3.3-1.9" />
    <path d="M13.5 12.6 19.1 7a1.75 1.75 0 0 0-2.48-2.48l-5.6 5.6-.82 3.3 3.3-.82Z" />
  </svg>
);

export const IconPitchAnchor: React.FC<IconProps> = ({ size = 16, className }) => (
  <svg {...baseCurve(size)} className={className}>
    <path d="M4 17.5C7 17.5 8 13.8 9.8 12.6" />
    <path d="M14.2 11.4C16 10.2 17 6.5 20 6.5" />
    <circle cx="12" cy="12" r="2.35" />
    <circle cx="4.2" cy="17.5" r="1.4" fill="currentColor" stroke="none" />
    <circle cx="19.8" cy="6.5" r="1.4" fill="currentColor" stroke="none" />
  </svg>
);

export const IconSmoothBrush: React.FC<IconProps> = ({ size = 16, className }) => (
  <svg {...baseCurve(size)} className={className}>
    <path d="M3.5 15.2c2.4-4.8 5.2-4.8 8.5 0s6.1 4.8 8.5 0" />
    <path d="M5.2 9.4c2-3.2 4.4-3.2 6.8 0s4.8 3.2 6.8 0" opacity="0.48" />
  </svg>
);

export const IconEraser: React.FC<IconProps> = ({ size = 16, className }) => (
  <svg {...baseCurve(size)} className={className}>
    <path d="M7.5 19.5h12" />
    <path d="m14.2 5.2 4.9 4.9a1.55 1.55 0 0 1 0 2.2l-6.3 6.3a1.55 1.55 0 0 1-1.1.45H7.5a1.55 1.55 0 0 1-1.1-.45L4.6 16.8a1.55 1.55 0 0 1 0-2.2l7.4-7.4a1.55 1.55 0 0 1 2.2 0Z" />
    <path d="m9.4 9.9 4.7 4.7" />
  </svg>
);

export const IconPitchWave: React.FC<IconProps> = ({ size = 16, className }) => (
  <svg {...baseCurve(size)} className={className}>
    <path d="M3.5 16h5.2" opacity="0.42" />
    <path d="M14.2 8.5h6.3" opacity="0.42" />
    <path d="M3.5 16c2.6 0 4.1-1.2 5.7-4s2.9-3.8 5.1-3.8c1.6 0 2.4 1.5 3.6 1.5 1 0 1.8-.9 2.6-2.4" />
    <circle cx="11.9" cy="10.1" r="1.4" fill="currentColor" stroke="none" />
  </svg>
);

export const IconRetakeDice: React.FC<IconProps> = ({ size = 16, className }) => (
  <svg {...baseCurve(size)} className={className}>
    <rect x="4" y="4" width="16" height="16" rx="3.2" />
    <circle cx="8.5" cy="8.5" r="1.15" fill="currentColor" stroke="none" />
    <circle cx="15.5" cy="8.5" r="1.15" fill="currentColor" stroke="none" />
    <circle cx="12" cy="12" r="1.15" fill="currentColor" stroke="none" />
    <circle cx="8.5" cy="15.5" r="1.15" fill="currentColor" stroke="none" />
    <circle cx="15.5" cy="15.5" r="1.15" fill="currentColor" stroke="none" />
  </svg>
);

export const IconExpressionLanes: React.FC<IconProps> = ({ size = 16, className }) => (
  <svg {...baseCurve(size)} className={className}>
    <circle cx="4.5" cy="7.5" r="1.3" fill="currentColor" stroke="none" />
    <circle cx="4.5" cy="16.5" r="1.3" fill="currentColor" stroke="none" />
    <path d="M3.5 12h17" opacity="0.3" />
    <path d="M8.2 9.1c2-3.4 4.3-3.4 6.3 0 1.4 2.2 3.1 1.7 5.8-2.3" />
    <path d="M8.2 17.8c2.6 0 4.1-3.6 6.8-3.6 1.9 0 3.1 2.3 5.3 2.3" />
  </svg>
);

export const IconSlotAdd: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12.5 5.5H6a2.2 2.2 0 0 0-2.2 2.2v8.6A2.2 2.2 0 0 0 6 18.5h12a2.2 2.2 0 0 0 2.2-2.2v-4.2" />
    <path d="M7.5 12h5.5" />
    <path d="M17.8 3.5v5.6M15 6.3h5.6" />
  </svg>
);

export const IconSlotRegroup: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M7.5 4.8H5.4a1.6 1.6 0 0 0-1.6 1.6v11.2a1.6 1.6 0 0 0 1.6 1.6h2.1" />
    <path d="M16.5 4.8h2.1a1.6 1.6 0 0 1 1.6 1.6v11.2a1.6 1.6 0 0 1-1.6 1.6h-2.1" />
    <path d="M8.5 9.2h7" />
    <path d="M8.5 12.6h5.4" />
    <path d="M8.5 16h3.8" />
  </svg>
);

export const IconLyricClear: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4.5 7.5h8.5" />
    <path d="M4.5 12h6" />
    <path d="M4.5 16.5h4.5" />
    <path d="M14.5 11.5l5.5 5.5" />
    <path d="M20 11.5l-5.5 5.5" />
  </svg>
);

export const IconLegato: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="3" y="12.5" width="9" height="4.8" rx="1.4" />
    <rect x="12" y="10.2" width="9" height="4.8" rx="1.4" />
    <path d="M6.5 9.8C8.8 5.2 14.2 4.6 17.5 7.6" />
  </svg>
);

export const IconPaste: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M9 4.5h6a1 1 0 0 1 1 1v1.2H8V5.5a1 1 0 0 1 1-1Z" />
    <path d="M16 5.8h1.5a2 2 0 0 1 2 2v10.7a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2V7.8a2 2 0 0 1 2-2H8" />
    <path d="M12 10.5v6" />
    <path d="m9.4 13.9 2.6 2.6 2.6-2.6" />
  </svg>
);

export const IconSlurNote: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4.5 10.5c2.2-4.2 12.8-4.2 15 0" />
    <path d="M7.5 15h9" strokeWidth={2.0} />
  </svg>
);

export const IconSelectAll: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="3.5" y="4" width="17" height="16" rx="2.4" strokeDasharray="3.2 2.4" />
    <path d="M7.5 9.5h4.5" />
    <path d="M12 14h4.5" />
  </svg>
);

export const IconLoopRange: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M6.5 5.5H4.2v13h2.3" />
    <path d="M17.5 5.5h2.3v13h-2.3" />
    <polygon points="10 8.2 15.8 12 10 15.8 10 8.2" fill="currentColor" stroke="none" />
  </svg>
);

export const IconAiStudio: React.FC<IconProps> = ({ size = 15, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 3.2 14 9l5.8 2-5.8 2-2 5.8-2-5.8L4.2 11 10 9l2-5.8Z" />
    <path d="M18.2 4.2v2.6M16.9 5.5h2.6" />
    <circle cx="5.8" cy="18.2" r="1.15" fill="currentColor" stroke="none" />
  </svg>
);

export const IconSend: React.FC<IconProps> = ({ size = 14, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 19V5.5" />
    <path d="m6.5 11 5.5-5.5L17.5 11" />
  </svg>
);

export const IconFocusTarget: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="12" cy="12" r="5.5" />
    <circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none" />
    <path d="M12 3v3M12 18v3M3 12h3M18 12h3" />
  </svg>
);

export const IconStepRevert: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M8.5 7.5H4.5v4" />
    <path d="M4.8 11.5a7.5 7.5 0 1 1 2.1 5.3" />
  </svg>
);

export const IconStepRestore: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M15.5 7.5h4v4" />
    <path d="M19.2 11.5a7.5 7.5 0 1 0-2.1 5.3" />
  </svg>
);

export const IconCheckpoint: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M5 4.5v15" />
    <path d="M5 5.5h10.5l-2.4 4 2.4 4H5" />
  </svg>
);

export const IconThinking: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 4.5a6.5 6.5 0 0 1 5.5 10c-.7 1.1-1.3 2-1.5 3.2H8c-.2-1.2-.8-2.1-1.5-3.2A6.5 6.5 0 0 1 12 4.5Z" />
    <path d="M9.5 20h5" />
    <path d="M10 11.2c.6-.8 1.3-1.2 2-1.2s1.4.4 2 1.2" />
  </svg>
);

export const IconToolNode: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <path d="m14.8 6.4 2.8 2.8-8.2 8.2-3.4.6.6-3.4 8.2-8.2Z" />
    <path d="m12.8 8.4 2.8 2.8" />
    <path d="M16.5 4.7a2 2 0 0 1 2.8 2.8l-1.7 1.7-2.8-2.8 1.7-1.7Z" />
  </svg>
);

export const IconShieldGuard: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M12 3.2 5.2 6v5.7c0 4.3 2.9 7.6 6.8 9.1 3.9-1.5 6.8-4.8 6.8-9.1V6L12 3.2Z" />
    <path d="M12 8.5v3.8" />
    <circle cx="12" cy="15.3" r="0.9" fill="currentColor" stroke="none" />
  </svg>
);

export const IconAlertCircle: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 8v4.5" />
    <circle cx="12" cy="15.8" r="0.9" fill="currentColor" stroke="none" />
  </svg>
);

export const IconCpuDriver: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <rect x="6.5" y="6.5" width="11" height="11" rx="2" />
    <rect x="9.5" y="9.5" width="5" height="5" rx="0.8" />
    <path d="M9.5 3.5v3M14.5 3.5v3M9.5 17.5v3M14.5 17.5v3M3.5 9.5h3M3.5 14.5h3M17.5 9.5h3M17.5 14.5h3" />
  </svg>
);

export const IconMcpBridge: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="6.2" cy="12" r="2.6" />
    <circle cx="17.8" cy="6.8" r="2.4" />
    <circle cx="17.8" cy="17.2" r="2.4" />
    <path d="M8.6 10.9 15.5 7.8" />
    <path d="M8.6 13.1 15.5 16.2" />
  </svg>
);

export const IconHistoryClock: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M4.5 12a7.5 7.5 0 1 1 2.2 5.3" />
    <path d="M4.5 7.5v4.5H9" />
    <path d="M12 8.2v4.2l2.8 1.8" />
  </svg>
);

export const IconContextLink: React.FC<IconProps> = ({ size = 13.5, className }) => (
  <svg {...base(size)} className={className}>
    <path d="M10.2 13.8 13.8 10.2" />
    <path d="M9 15.2 7.2 17a3.2 3.2 0 0 1-4.5-4.5L4.5 10.7a3.2 3.2 0 0 1 4.5 0" />
    <path d="M15 8.8 16.8 7a3.2 3.2 0 0 1 4.5 4.5l-1.8 1.8a3.2 3.2 0 0 1-4.5 0" />
  </svg>
);

export const IconPin: React.FC<IconProps & { active?: boolean }> = ({
  size = 13.5,
  active = false,
  className,
}) => (
  <svg
    {...base(size)}
    className={className}
    fill={active ? "currentColor" : "none"}
    fillOpacity={active ? 0.2 : 0}
  >
    <path d="M9.5 4.5h5l-1 5.5 3 2.5v1.5h-9v-1.5l3-2.5-1-5.5Z" />
    <path d="M12 14v6" />
  </svg>
);

export const IconTranslucent: React.FC<IconProps & { active?: boolean }> = ({
  size = 13.5,
  active = false,
  className,
}) => (
  <svg {...base(size)} className={className}>
    <rect
      x="3.8"
      y="3.8"
      width="11.2"
      height="11.2"
      rx="2.2"
      strokeDasharray={active ? undefined : "2.4 2.2"}
      opacity={active ? 0.52 : 0.72}
    />
    <rect
      x="9"
      y="9"
      width="11.2"
      height="11.2"
      rx="2.2"
      fill={active ? "currentColor" : "none"}
      fillOpacity={active ? 0.22 : 0}
    />
  </svg>
);

export const IconRollToggle: React.FC<IconProps & { collapsed?: boolean }> = ({
  size = 13.5,
  collapsed = false,
  className,
}) => (
  <svg {...base(size)} className={className}>
    <path d="M5 6.5h14" />
    <path
      d="m8 16 4-4.2L16 16"
      style={{
        transformOrigin: "12px 14px",
        transform: collapsed ? "rotate(180deg)" : "rotate(0deg)",
        transition: "transform 160ms ease",
      }}
    />
  </svg>
);

export const IconKey: React.FC<IconProps> = ({ size = 13, className }) => (
  <svg {...base(size)} className={className}>
    <circle cx="8.2" cy="14.2" r="3.6" />
    <path d="m11 11.4 7.8-7.8" />
    <path d="m15.6 6.8 2.4 2.4" />
    <path d="m17.8 4.6 2 2" />
  </svg>
);

export const IconCornerGrip: React.FC<IconProps> = ({ size = 10, className }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 10 10"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.35}
    strokeLinecap="round"
    className={className}
  >
    <path d="M8.8 3.2 3.2 8.8" />
    <path d="M8.8 6.8 6.8 8.8" />
  </svg>
);
