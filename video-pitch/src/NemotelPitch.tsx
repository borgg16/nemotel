import React, { useEffect, useState } from "react";
import { AbsoluteFill, Audio, Series, continueRender, delayRender, staticFile } from "remotion";
import manifestEn from "./audio-manifest-en.json";
import manifestEs from "./audio-manifest.json";
import { COPY, Locale } from "./copy";
import { Act1Hook } from "./scenes/Act1Hook";
import { Act2Clarity } from "./scenes/Act2Clarity";
import { Act3Security } from "./scenes/Act3Security";
import { Act4Continuum } from "./scenes/Act4Continuum";
import { Act5Bento } from "./scenes/Act5Bento";
import { Act6Close } from "./scenes/Act6Close";
import { THEME } from "./theme";

const FONTS_CSS =
  "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap";

export const NemotelPitch: React.FC<{ locale?: Locale }> = ({ locale = "es" }) => {
  const [handle] = useState(() => delayRender("Cargando tipografías Inter y JetBrains Mono"));

  useEffect(() => {
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      continueRender(handle);
    };
    const timer = window.setTimeout(finish, 2500);
    const existing = document.querySelector('link[data-nemotel-fonts="1"]');
    if (existing) {
      document.fonts.ready.then(finish).catch(finish);
      return () => window.clearTimeout(timer);
    }
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = FONTS_CSS;
    link.setAttribute("data-nemotel-fonts", "1");
    link.onload = () => {
      document.fonts.ready.then(finish).catch(finish);
    };
    link.onerror = finish;
    document.head.appendChild(link);
    return () => window.clearTimeout(timer);
  }, [handle]);

  const { acts } = locale === "en" ? manifestEn : manifestEs;
  const ambientAudio = COPY[locale].ambientAudio;

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas }}>
      <Audio src={staticFile(ambientAudio)} volume={0.14} />
      <Series>
        <Series.Sequence durationInFrames={acts.act1.frames}>
          <Act1Hook audioFile={acts.act1.file} durationFrames={acts.act1.frames} locale={locale} />
        </Series.Sequence>
        <Series.Sequence durationInFrames={acts.act2.frames}>
          <Act2Clarity audioFile={acts.act2.file} durationFrames={acts.act2.frames} locale={locale} />
        </Series.Sequence>
        <Series.Sequence durationInFrames={acts.act3.frames}>
          <Act3Security audioFile={acts.act3.file} durationFrames={acts.act3.frames} locale={locale} />
        </Series.Sequence>
        <Series.Sequence durationInFrames={acts.act4.frames}>
          <Act4Continuum audioFile={acts.act4.file} durationFrames={acts.act4.frames} locale={locale} />
        </Series.Sequence>
        <Series.Sequence durationInFrames={acts.act5.frames}>
          <Act5Bento audioFile={acts.act5.file} durationFrames={acts.act5.frames} locale={locale} />
        </Series.Sequence>
        <Series.Sequence durationInFrames={acts.act6.frames}>
          <Act6Close audioFile={acts.act6.file} durationFrames={acts.act6.frames} locale={locale} />
        </Series.Sequence>
      </Series>
    </AbsoluteFill>
  );
};
