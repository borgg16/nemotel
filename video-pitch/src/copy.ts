import { THEME } from "./theme";

export type Locale = "es" | "en";

export interface CueItem {
  from: number;
  to: number;
  text: string;
}

export interface BentoCardCopy {
  kpi: string;
  label: string;
  detail: string;
  color: string;
  thumb?: string;
}

export interface PitchCopy {
  ambientAudio: string;
  act1: {
    eyebrow: string;
    title: string;
    subtitle: string;
    logoSubtitle: string;
    cues: [string, string, string];
  };
  act2: {
    seg1: { eyebrow: string; title: string; videoSrc: string };
    seg2: { eyebrow: string; title: string; src: string };
    seg3: { eyebrow: string; title: string; src: string; badgeText: string };
    cues: [string, string, string];
  };
  act3: {
    seg1: { eyebrow: string; title: string; videoSrc: string; badgeText: string };
    seg2: { eyebrow: string; title: string; videoSrc: string; badgeText: string };
    seg3: { eyebrow: string; title: string; src: string };
    cues: [string, string, string];
  };
  act4: {
    pause: { eyebrow: string; title: string; subtitle: string };
    diagram: {
      eyebrow: string;
      titleFailover: string;
      titleNormal: string;
      subtitle: string;
      nodes: {
        cloudModel: string;
        cloudDead: string;
        cloudAlive: string;
        fogModel: string;
        fogAvailable: string;
        edgeLabel: string;
        edgeModel: string;
        edgeFailover: string;
        edgePreloaded: string;
      };
    };
    demo: { eyebrow: string; title: string; videoSrc: string; badgeText: string };
    cues: [string, string, string];
  };
  act5: {
    eyebrow: string;
    title: string;
    cards: BentoCardCopy[];
    cues: [string, string];
  };
  act6: {
    headline: string;
    stack: string;
  };
}

export const COPY: Record<Locale, PitchCopy> = {
  es: {
    ambientAudio: "audio/ambient_bed.wav",
    act1: {
      eyebrow: "El punto ciego del 5G privado",
      title: "Demasiado crítico para ir a ciegas.",
      subtitle: "Ocho terminales abiertas. Gigabytes de ruido radioeléctrico. Cero correlación.",
      logoSubtitle: "Consola unificada para redes 5G privadas.",
      cues: [
        "Las redes 5G privadas crecen, pero operarlas sigue viéndose así.",
        "8 terminales, ruido radioeléctrico y cero puente entre radio, core y seguridad.",
        "Hasta hoy. Esto es NEMOTEL.",
      ],
    },
    act2: {
      seg1: {
        eyebrow: "Visión unificada · 250 ms",
        title: "Toda tu red 5G. En un vistazo.",
        videoSrc: "demos/demo-01-navegacion.mp4",
      },
      seg2: {
        eyebrow: "gNB OCUDU · Core Open5GS · UEs · Host",
        title: "Del estado global a cada interfaz N2, N3 y N6.",
        src: "captures/02-salud-estado-2560.jpg",
      },
      seg3: {
        eyebrow: "Arquitectura segura por diseño",
        title: "Cero privilegios root en la interfaz web.",
        src: "captures/03-salud-laboratorio-2560.jpg",
        badgeText: "API sin root · Arranque verificado en 9 pasos",
      },
      cues: [
        "Estación base, core 5G y dispositivos en una consola de precisión.",
        "En 3 segundos sabes qué funciona y qué exige atención.",
        "La web jamás corre como root: acciones aisladas y verificadas.",
      ],
    },
    act3: {
      seg1: {
        eyebrow: "Detección explicable · Reglas con umbrales",
        title: "Seguridad explicable. Cero cajas negras.",
        videoSrc: "demos/demo-02-seguridad.mp4",
        badgeText: "UE 4603 · Riesgo 90/100",
      },
      seg2: {
        eyebrow: "Trazabilidad total",
        title: "De la anomalía al paquete Wireshark en dos clics.",
        videoSrc: "demos/demo-03-wireshark.mp4",
        badgeText: "tshark -V + orden Wireshark",
      },
      seg3: {
        eyebrow: "Gobernanza graduable",
        title: "Tú decides: avisar, aprobar o contener al instante.",
        src: "captures/07-seguridad-politicas-2560.jpg",
      },
      cues: [
        "Riesgo calculado en tiempo real con reglas, puntos y línea exacta de log.",
        "Salto directo al árbol tshark y a la orden de Wireshark ya filtrada.",
        "Políticas graduables: Solo avisar, Semiautomático o Automático.",
      ],
    },
    act4: {
      pause: {
        eyebrow: "One more thing…",
        title: "Pero aún falta algo.",
        subtitle: "¿Qué ocurre cuando cae la nube en mitad de una incidencia?",
      },
      diagram: {
        eyebrow: "Continuo Edge · Fog · Cloud",
        titleFailover: "Cae la nube. El Edge toma el relevo al instante.",
        titleNormal: "Resiliencia total ante cortes externos.",
        subtitle: "La misma conversación continúa sin pérdida de contexto en tu servidor local.",
        nodes: {
          cloudModel: "qwen3.5:32b · Remoto",
          cloudDead: "SIN ENLACE",
          cloudAlive: "ACTIVO",
          fogModel: "qwen3.5:14b · Campus",
          fogAvailable: "DISPONIBLE",
          edgeLabel: "EDGE LOCAL",
          edgeModel: "qwen3.5:9b · Ollama en el rack",
          edgeFailover: "CONMUTADO · EN USO",
          edgePreloaded: "PRECARGADO",
        },
      },
      demo: {
        eyebrow: "Asistente con aprobación humana obligatoria",
        title: "Ninguna IA toca tu red sin tu clic de aprobación.",
        videoSrc: "demos/demo-05-asistente.mp4",
        badgeText: "Edge local · Aprobación humana verificada",
      },
      cues: [
        "Pero aún falta algo…",
        "Si cae Cloud, conmuta automáticamente a Ollama local en el Edge.",
        "Propone acciones auditadas, siempre bajo aprobación humana explícita.",
      ],
    },
    act5: {
      eyebrow: "Ingeniería lista para producción y escala",
      title: "Construido con rigor. Listo para enseñar hoy.",
      cards: [
        {
          kpi: "~250 ms",
          label: "Carga inicial nativa",
          detail: "HTML/ES Modules sin bloat · Bilingüe ES / EN",
          color: THEME.gnb,
        },
        {
          kpi: "899",
          label: "Pruebas automatizadas",
          detail: "Arquitectura modular SOLID y regresión continua",
          color: THEME.ue,
        },
        {
          kpi: "WCAG 2.2",
          label: "Accesibilidad AA",
          detail: "Teclado, lector de pantalla, móvil y tema claro/oscuro",
          color: THEME.accent,
        },
        {
          kpi: "50",
          label: "Perfiles de beta testers",
          detail: "Validado con perfiles RAN, Core, SecOps, QA y NOC",
          color: THEME.warning,
        },
        {
          kpi: "< 2 min",
          label: "Modo Demo instantáneo",
          detail: "Evalúa y vende el producto con --mock sin hardware 5G",
          color: THEME.core,
          thumb: "demos/demo-04-mapa.mp4",
        },
        {
          kpi: "Edge–Cloud",
          label: "Soberanía total de IA",
          detail: "Continuo Cloud → Fog → Edge con auditoría inalterable",
          color: THEME.accent,
        },
      ],
      cues: [
        "250 ms de carga, 899 pruebas en verde y accesibilidad WCAG 2.2 AA.",
        "Validado por 50 perfiles y demostrable en 2 minutos con --mock.",
      ],
    },
    act6: {
      headline: "El sistema operativo visual para las redes 5G privadas.",
      stack: "Open5GS · OCUDU gNB · ZeroMQ / RF · Edge–Cloud AI",
    },
  },
  en: {
    ambientAudio: "audio-en/ambient_bed.wav",
    act1: {
      eyebrow: "The private 5G blind spot",
      title: "Too critical to fly blind.",
      subtitle: "Eight open terminals. Gigabytes of radio noise. Zero correlation.",
      logoSubtitle: "Unified console for private 5G networks.",
      cues: [
        "Private 5G networks are scaling fast, yet operations still look like this.",
        "8 terminals, radio noise, and zero bridge between RAN, core, and security.",
        "Until today. This is NEMOTEL.",
      ],
    },
    act2: {
      seg1: {
        eyebrow: "Unified view · 250 ms",
        title: "Your entire 5G network. At a glance.",
        videoSrc: "demos-en/demo-01-navegacion.mp4",
      },
      seg2: {
        eyebrow: "OCUDU gNB · Open5GS Core · UEs · Host",
        title: "From global health down to N2, N3, and N6.",
        src: "captures-en/02-salud-estado-2560.jpg",
      },
      seg3: {
        eyebrow: "Secure by design",
        title: "Zero root privileges in the web interface.",
        src: "captures-en/03-salud-laboratorio-2560.jpg",
        badgeText: "Rootless API · 9-step verified startup",
      },
      cues: [
        "Base station, 5G core, and devices unified in one precision console.",
        "In 3 seconds you know what works and what demands your attention.",
        "The web app never runs as root: isolated and verified actions.",
      ],
    },
    act3: {
      seg1: {
        eyebrow: "Explainable detection · Rule thresholds",
        title: "Explainable security. Zero black boxes.",
        videoSrc: "demos-en/demo-02-seguridad.mp4",
        badgeText: "UE 4603 · Risk 90/100",
      },
      seg2: {
        eyebrow: "Full traceability",
        title: "From anomaly to Wireshark packet in two clicks.",
        videoSrc: "demos-en/demo-03-wireshark.mp4",
        badgeText: "tshark -V + Wireshark command",
      },
      seg3: {
        eyebrow: "Graduated governance",
        title: "You decide: alert, approve, or contain instantly.",
        src: "captures-en/07-seguridad-politicas-2560.jpg",
      },
      cues: [
        "Real-time risk scoring with transparent rules, points, and exact log lines.",
        "Direct jump to the decoded tshark tree and ready-to-copy Wireshark command.",
        "Graduated policies: Alert only, Semi-automatic, or Automatic.",
      ],
    },
    act4: {
      pause: {
        eyebrow: "One more thing…",
        title: "One more thing.",
        subtitle: "What happens when the cloud drops mid-incident?",
      },
      diagram: {
        eyebrow: "Edge · Fog · Cloud Continuum",
        titleFailover: "Cloud drops. Edge takes over instantly.",
        titleNormal: "Full resilience during external outages.",
        subtitle: "The same conversation continues with zero context loss on your local server.",
        nodes: {
          cloudModel: "qwen3.5:32b · Remote",
          cloudDead: "OFFLINE",
          cloudAlive: "ACTIVE",
          fogModel: "qwen3.5:14b · Campus",
          fogAvailable: "AVAILABLE",
          edgeLabel: "LOCAL EDGE",
          edgeModel: "qwen3.5:9b · Local Ollama on rack",
          edgeFailover: "FAILED OVER · IN USE",
          edgePreloaded: "PRELOADED",
        },
      },
      demo: {
        eyebrow: "Assistant with mandatory human approval",
        title: "No AI touches your network without your approval click.",
        videoSrc: "demos-en/demo-05-asistente.mp4",
        badgeText: "Local Edge · Verified human approval",
      },
      cues: [
        "One more thing…",
        "When Cloud fails, it switches automatically to local Ollama at the Edge.",
        "Audited action plans, always gated by explicit human approval.",
      ],
    },
    act5: {
      eyebrow: "Production-grade engineering ready to scale",
      title: "Built with rigor. Ready to demo today.",
      cards: [
        {
          kpi: "~250 ms",
          label: "Native initial load",
          detail: "Zero-bloat HTML/ES Modules · Bilingual EN / ES",
          color: THEME.gnb,
        },
        {
          kpi: "899",
          label: "Automated tests",
          detail: "SOLID modular architecture and continuous regression",
          color: THEME.ue,
        },
        {
          kpi: "WCAG 2.2",
          label: "AA Accessibility",
          detail: "Keyboard, screen reader, mobile, and dark/light themes",
          color: THEME.accent,
        },
        {
          kpi: "50",
          label: "Beta tester profiles",
          detail: "Validated across RAN, Core, SecOps, QA, and NOC profiles",
          color: THEME.warning,
        },
        {
          kpi: "< 2 min",
          label: "Instant Demo Mode",
          detail: "Evaluate and pitch with --mock without 5G hardware",
          color: THEME.core,
          thumb: "demos-en/demo-04-mapa.mp4",
        },
        {
          kpi: "Edge–Cloud",
          label: "Full AI sovereignty",
          detail: "Cloud → Fog → Edge continuum with immutable audit trail",
          color: THEME.accent,
        },
      ],
      cues: [
        "250 ms load time, 899 passing tests, and WCAG 2.2 AA accessibility.",
        "Validated by 50 testers and demo-ready in 2 minutes with --mock.",
      ],
    },
    act6: {
      headline: "The visual operating system for private 5G networks.",
      stack: "Open5GS · OCUDU gNB · ZeroMQ / RF · Edge–Cloud AI",
    },
  },
};
