import React, { useState, useEffect, useMemo, useRef, useCallback } from "react";
import {
  fetchStudyOverview,
  completeStudyLesson,
  markChapterVideoWatched,
} from "../api/studyApi";
import { getChapterVideo } from "../config/chapterVideos";

const REQUIRED_VIDEO_WATCH_PERCENT = 80;
const MAX_CONTINUOUS_DELTA_SECONDS = 3.5;

// Client-side cache & in-flight deduplication so StrictMode / tab switches never stall
const STUDY_OVERVIEW_CACHE = new Map();
const IN_FLIGHT_OVERVIEW_REQUESTS = new Map();
let ytApiLoadPromise = null;

const STOP_WORDS = new Set([
  "the",
  "and",
  "for",
  "with",
  "from",
  "into",
  "that",
  "this",
  "what",
  "when",
  "how",
  "why",
  "introduction",
  "basic",
  "basics",
  "overview",
  "part",
  "chapter",
  "summary",
  "quiz",
]);

function getOverviewCacheKey(token, chapterIndex) {
  return `${token || "anon"}::${chapterIndex || "default"}`;
}

function fetchStudyOverviewDeduplicated(token, chapterIndex) {
  const key = getOverviewCacheKey(token, chapterIndex);
  if (IN_FLIGHT_OVERVIEW_REQUESTS.has(key)) {
    return IN_FLIGHT_OVERVIEW_REQUESTS.get(key);
  }

  const reqPromise = fetchStudyOverview(token, chapterIndex)
    .then((data) => {
      STUDY_OVERVIEW_CACHE.set(key, data);
      if (data?.chapter_index) {
        STUDY_OVERVIEW_CACHE.set(
          getOverviewCacheKey(token, data.chapter_index),
          data
        );
      }
      return data;
    })
    .finally(() => {
      IN_FLIGHT_OVERVIEW_REQUESTS.delete(key);
    });

  IN_FLIGHT_OVERVIEW_REQUESTS.set(key, reqPromise);
  return reqPromise;
}

function updateCachedOverview(token, chapterIndex, updaterFn) {
  const specificKey = getOverviewCacheKey(token, chapterIndex);
  const defaultKey = getOverviewCacheKey(token, null);

  if (STUDY_OVERVIEW_CACHE.has(specificKey)) {
    STUDY_OVERVIEW_CACHE.set(
      specificKey,
      updaterFn(STUDY_OVERVIEW_CACHE.get(specificKey))
    );
  }
  const defaultEntry = STUDY_OVERVIEW_CACHE.get(defaultKey);
  if (defaultEntry && defaultEntry.chapter_index === chapterIndex) {
    STUDY_OVERVIEW_CACHE.set(defaultKey, updaterFn(defaultEntry));
  }
}

/**
 * Strips leading LearnCpp section numbers like "1.6 — ", "3.x - ", "10.2: "
 * so only the clean topic name is displayed.
 */
function cleanReferenceTopicName(rawTitle = "") {
  return String(rawTitle)
    .replace(
      /^\s*(?:chapter\s+)?\d+(?:\.(?:\d+|[xX]))*[a-z]?\s*(?:[-–—:|.]\s*|\s+)/i,
      ""
    )
    .trim();
}

/**
 * Matches each lesson reference to its most relevant section inside the lesson
 * based on keyword overlap with section headings and paragraphs.
 */
function mapReferencesToSections(sections = [], references = []) {
  const sectionRefs = sections.map(() => []);
  if (!sections.length || !references.length) return sectionRefs;

  const seenUrls = new Set();
  const uniqueRefs = [];

  for (const ref of references) {
    if (!ref?.source_url) continue;
    const topicName = cleanReferenceTopicName(ref.title);
    if (!topicName) continue;
    const dedupeKey = `${ref.source_url}::${topicName.toLowerCase()}`;
    if (seenUrls.has(dedupeKey)) continue;
    seenUrls.add(dedupeKey);
    uniqueRefs.push({
      topicName,
      source_url: ref.source_url,
    });
  }

  for (const ref of uniqueRefs) {
    const keywords = ref.topicName
      .toLowerCase()
      .replace(/[^a-z0-9_+\s]/g, " ")
      .split(/\s+/)
      .filter((w) => w.length >= 3 && !STOP_WORDS.has(w));

    let bestSectionIdx = -1;
    let bestScore = 0;

    sections.forEach((sec, idx) => {
      const headingText = String(sec.heading || "").toLowerCase();
      const bodyText = Array.isArray(sec.paragraphs)
        ? sec.paragraphs.join(" ").toLowerCase()
        : "";

      let score = 0;
      for (const kw of keywords) {
        if (headingText.includes(kw)) score += 3;
        if (bodyText.includes(kw)) score += 1;
      }

      if (score > bestScore) {
        bestScore = score;
        bestSectionIdx = idx;
      }
    });

    const targetIdx =
      bestSectionIdx >= 0 ? bestSectionIdx : sections.length - 1;
    sectionRefs[targetIdx].push(ref);
  }

  return sectionRefs;
}

/**
 * Splits a paragraph containing embedded ```cpp ... ``` or ``` ... ``` fenced blocks
 * into clean text segments and structured code/output card blocks.
 */
function parseParagraphSegments(rawPara) {
  if (typeof rawPara !== "string" || !rawPara.includes("```")) {
    return [{ type: "text", text: rawPara }];
  }

  const fenceRegex = /```([a-zA-Z0-9_+-]*)\s*([\s\S]*?)```/g;
  const segments = [];
  let lastIndex = 0;
  let match;
  let pendingOutputLabel = false;

  while ((match = fenceRegex.exec(rawPara)) !== null) {
    const precedingText = rawPara.slice(lastIndex, match.index).trim();

    if (precedingText) {
      if (/^(?:expected\s+(?:program\s+)?)?output\s*:?$/i.test(precedingText)) {
        pendingOutputLabel = true;
      } else {
        const trailingOutputMatch = precedingText.match(
          /([\s\S]*?)(?:\s*\b(?:expected\s+(?:program\s+)?)?output\s*:)$/i
        );
        if (trailingOutputMatch) {
          const cleanBefore = trailingOutputMatch[1].trim();
          if (cleanBefore) {
            segments.push({ type: "text", text: cleanBefore });
          }
          pendingOutputLabel = true;
        } else {
          segments.push({ type: "text", text: precedingText });
        }
      }
    }

    const lang = (match[1] || "").trim().toLowerCase();
    const codeBody = (match[2] || "").replace(/^\n+|\n+$/g, "");
    const isCpp =
      !pendingOutputLabel &&
      (lang === "cpp" ||
        lang === "c++" ||
        lang === "c" ||
        (!lang &&
          /(?:#include\s*<|int\s+main\s*\(|std::|cout\s*<<)/.test(codeBody)));

    segments.push({
      type: "code_block",
      block: {
        kind: isCpp ? "cpp" : "output",
        code: codeBody,
      },
    });

    pendingOutputLabel = false;
    lastIndex = fenceRegex.lastIndex;
  }

  const trailingText = rawPara.slice(lastIndex).trim();
  if (trailingText) {
    segments.push({ type: "text", text: trailingText });
  }

  return segments.length ? segments : [{ type: "text", text: rawPara }];
}

/**
 * Converts Markdown-style **bold**, *italic*, and `inline code` in seeded MongoDB text
 * into clean React elements without raw asterisks or backticks.
 */
function renderFormattedText(rawText) {
  if (typeof rawText !== "string" || !rawText) return rawText;

  const tokenRegex = /(\*\*[^*\n]+\*\*|\*(?!\s)[^*\n]+?(?<!\s)\*|`[^`\n]+`)/g;
  const parts = rawText.split(tokenRegex);

  return parts.map((part, idx) => {
    if (!part) return null;

    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-bold text-[#0F172A] dark:text-white">
          {part.slice(2, -2)}
        </strong>
      );
    }

    if (
      part.startsWith("*") &&
      part.endsWith("*") &&
      !part.startsWith("**") &&
      part.length > 2
    ) {
      return (
        <em key={idx} className="italic text-[#0F172A] dark:text-slate-100">
          {part.slice(1, -1)}
        </em>
      );
    }

    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[12px] font-semibold text-[#2563EB] dark:bg-slate-800 dark:text-blue-300"
        >
          {part.slice(1, -1)}
        </code>
      );
    }

    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function loadYouTubeIframeAPI() {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("Window unavailable"));
  }
  if (window.YT && window.YT.Player) {
    return Promise.resolve(window.YT);
  }
  if (ytApiLoadPromise) {
    return ytApiLoadPromise;
  }

  ytApiLoadPromise = new Promise((resolve, reject) => {
    if (!document.querySelector('link[href="[https://www.youtube.com](https://www.youtube.com)"]')) {
      const preconnectYt = document.createElement("link");
      preconnectYt.rel = "preconnect";
      preconnectYt.href = "[https://www.youtube.com](https://www.youtube.com)";
      document.head.appendChild(preconnectYt);

      const preconnectImg = document.createElement("link");
      preconnectImg.rel = "preconnect";
      preconnectImg.href = "[https://i.ytimg.com](https://i.ytimg.com)";
      document.head.appendChild(preconnectImg);
    }

    const existingScript = document.querySelector(
      'script[src="[https://www.youtube.com/iframe_api](https://www.youtube.com/iframe_api)"]'
    );
    const prevReady = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      if (typeof prevReady === "function") prevReady();
      if (window.YT && window.YT.Player) {
        resolve(window.YT);
      }
    };

    if (!existingScript) {
      const tag = document.createElement("script");
      tag.src = "[https://www.youtube.com/iframe_api](https://www.youtube.com/iframe_api)";
      tag.async = true;
      tag.onerror = () => {
        ytApiLoadPromise = null;
        reject(new Error("YouTube API blocked"));
      };
      document.head.appendChild(tag);
    }

    setTimeout(() => {
      if (window.YT && window.YT.Player) {
        resolve(window.YT);
      } else {
        ytApiLoadPromise = null;
        reject(new Error("YouTube API load timeout"));
      }
    }, 4500);
  });

  return ytApiLoadPromise;
}

if (typeof window !== "undefined") {
  loadYouTubeIframeAPI().catch(() => {});
}

function VideoLectureView({
  chapterIndex,
  chapterTitle,
  videoInfo,
  videoWatched,
  onVideoCredited,
  canAdvance,
  nextButtonLabel,
  onNextClick,
}) {
  const [useFallbackIframe, setUseFallbackIframe] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [skipNotice, setSkipNotice] = useState(false);

  const playerHostRef = useRef(null);
  const playerInstanceRef = useRef(null);
  const watchedBucketsRef = useRef(new Set());
  const lastMediaTimeRef = useRef(null);
  const creditedRef = useRef(videoWatched);

  useEffect(() => {
    creditedRef.current = videoWatched;
    if (videoWatched) {
      setSkipNotice(false);
    }
  }, [videoWatched]);

  useEffect(() => {
    watchedBucketsRef.current = new Set();
    lastMediaTimeRef.current = null;
    setIsPlaying(false);
    setSkipNotice(false);
    setUseFallbackIframe(false);
  }, [chapterIndex, videoInfo.videoId]);

  useEffect(() => {
    let cancelled = false;

    async function initPlayer() {
      try {
        const YT = await loadYouTubeIframeAPI();
        if (cancelled || !playerHostRef.current) return;

        if (playerInstanceRef.current?.destroy) {
          try {
            playerInstanceRef.current.destroy();
          } catch {
            // Ignore cleanup error
          }
        }

        playerHostRef.current.innerHTML = "";
        const mountNode = document.createElement("div");
        mountNode.style.width = "100%";
        mountNode.style.height = "100%";
        playerHostRef.current.appendChild(mountNode);

        playerInstanceRef.current = new YT.Player(mountNode, {
          videoId: videoInfo.videoId,
          playerVars: {
            rel: 0,
            modestbranding: 1,
            start: videoInfo.startSeconds || 0,
          },
          events: {
            onStateChange: (event) => {
              if (cancelled) return;
              const playing = event.data === YT.PlayerState.PLAYING;
              setIsPlaying(playing);

              if (playing && playerInstanceRef.current?.getCurrentTime) {
                lastMediaTimeRef.current = Number(
                  playerInstanceRef.current.getCurrentTime() || 0
                );
              } else {
                lastMediaTimeRef.current = null;
              }
            },
            onError: () => {
              if (!cancelled) {
                setUseFallbackIframe(true);
                setIsPlaying(false);
              }
            },
          },
        });
      } catch {
        if (!cancelled) {
          setUseFallbackIframe(true);
        }
      }
    }

    initPlayer();

    return () => {
      cancelled = true;
      setIsPlaying(false);
      lastMediaTimeRef.current = null;
      if (playerInstanceRef.current?.destroy) {
        try {
          playerInstanceRef.current.destroy();
        } catch {
          // Ignore cleanup error
        }
        playerInstanceRef.current = null;
      }
      if (playerHostRef.current) {
        playerHostRef.current.innerHTML = "";
      }
    };
  }, [videoInfo.videoId, videoInfo.startSeconds]);

  useEffect(() => {
    if (!isPlaying) return;

    const pollInterval = setInterval(() => {
      const player = playerInstanceRef.current;
      if (!player || typeof player.getCurrentTime !== "function") return;

      const totalVideoDuration = Number(player.getDuration?.() || 0);
      if (totalVideoDuration <= 0) return;

      const segStart = Math.max(0, Number(videoInfo.startSeconds || 0));
      const segEnd =
        videoInfo.endSeconds && videoInfo.endSeconds > segStart
          ? Math.min(totalVideoDuration, Number(videoInfo.endSeconds))
          : totalVideoDuration;
      const segDuration = Math.max(1, Math.floor(segEnd - segStart));

      const currentMedia = Number(player.getCurrentTime() || 0);
      const prevMedia = lastMediaTimeRef.current;

      if (prevMedia !== null) {
        const delta = currentMedia - prevMedia;

        if (delta > 0 && delta <= MAX_CONTINUOUS_DELTA_SECONDS) {
          const fromSec = Math.max(Math.floor(segStart), Math.floor(prevMedia));
          const toSec = Math.min(Math.floor(segEnd), Math.floor(currentMedia));
          for (let sec = fromSec; sec <= toSec; sec += 1) {
            watchedBucketsRef.current.add(sec);
          }
          if (skipNotice) setSkipNotice(false);
        } else if (delta > MAX_CONTINUOUS_DELTA_SECONDS) {
          if (!creditedRef.current) {
            setSkipNotice(true);
          }
        }
      }

      lastMediaTimeRef.current = currentMedia;

      const uniqueWatchedSeconds = watchedBucketsRef.current.size;
      const pct = Math.min(
        100,
        Math.floor((uniqueWatchedSeconds / segDuration) * 100)
      );

      if (!creditedRef.current && pct >= REQUIRED_VIDEO_WATCH_PERCENT) {
        creditedRef.current = true;
        setSkipNotice(false);
        onVideoCredited();
      }
    }, 500);

    return () => clearInterval(pollInterval);
  }, [
    isPlaying,
    videoInfo.startSeconds,
    videoInfo.endSeconds,
    skipNotice,
    onVideoCredited,
  ]);

  const fallbackEmbedSrc = `[https://www.youtube.com/embed/$](https://www.youtube.com/embed/$){videoInfo.videoId}?rel=0${
    videoInfo.startSeconds > 0 ? `&start=${videoInfo.startSeconds}` : ""
  }`;

  return (
    <div className="overflow-hidden rounded-md border border-[#E2E8F0] bg-white dark:border-slate-800 dark:bg-slate-900">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-5 py-4 dark:border-slate-800">
        <div>
          <span className="rounded bg-[#EFF6FF] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
            Chapter {chapterIndex} Video Lecture
          </span>
          <h2 className="mt-1.5 text-base font-bold text-[#0F172A] sm:text-lg dark:text-white">
            {videoInfo.title || chapterTitle}
          </h2>
        </div>

        {videoWatched && (
          <button
            type="button"
            disabled={!canAdvance}
            onClick={onNextClick}
            className="rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {nextButtonLabel}
          </button>
        )}
      </div>

      {skipNotice && !videoWatched && (
        <div className="border-b border-amber-200 bg-amber-50 px-5 py-2.5 text-xs font-medium text-amber-800 dark:border-amber-900/50 dark:bg-amber-950/40 dark:text-amber-300">
          Skipped parts do not count. Rewind and watch the missed section to unlock the next lesson.
        </div>
      )}

      <div className="aspect-video w-full bg-black">
        {useFallbackIframe ? (
          <iframe
            title={videoInfo.title}
            src={fallbackEmbedSrc}
            className="h-full w-full"
            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
            allowFullScreen
          />
        ) : (
          <div ref={playerHostRef} className="h-full w-full" />
        )}
      </div>

      <div className="border-t border-[#E2E8F0] bg-[#F8FAFC] px-5 py-3 text-xs text-[#475569] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-400">
        {videoWatched
          ? "Video lecture completed. Click Next Lesson above to continue through the reading sub-lessons."
          : "Watch this video lecture to automatically unlock the reading sub-lessons for this chapter."}
      </div>
    </div>
  );
}

function CodeOrOutputCard({ block, index, onOpenInWorkspace }) {
  const [copied, setCopied] = useState(false);

  const codeText = typeof block === "string" ? block : block.code;
  const isRunnableCpp = typeof block === "string" ? true : block.kind === "cpp";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(codeText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="overflow-hidden rounded-md border border-slate-800 bg-slate-950">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900 px-3.5 py-2">
        <span className="font-mono text-[11px] font-semibold text-slate-300">
          {isRunnableCpp
            ? typeof index === "number"
              ? `C++ Example ${index + 1}`
              : "C++ Code Example"
            : "Expected Program Output"}
        </span>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleCopy}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition-colors hover:border-blue-500 hover:text-white"
          >
            {copied ? "Copied!" : isRunnableCpp ? "Copy Code" : "Copy Output"}
          </button>

          {isRunnableCpp && onOpenInWorkspace && (
            <button
              type="button"
              onClick={() => onOpenInWorkspace(codeText)}
              className="rounded bg-[#2563EB] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
            >
              Open in C++ Workspace
            </button>
          )}
        </div>
      </div>

      <pre className="overflow-x-auto p-4 font-mono text-xs leading-relaxed text-slate-100">
        <code>{codeText}</code>
      </pre>
    </div>
  );
}

export default function StudyPage({
  token,
  selectedChapter,
  onSelectChapter,
  onNavigate,
  onAskAboutTopic,
  onOpenInWorkspace,
}) {
  const initialChapterIdx = selectedChapter?.chapter_index || null;
  const initialCachedData = token
    ? STUDY_OVERVIEW_CACHE.get(getOverviewCacheKey(token, initialChapterIdx)) ||
      null
    : null;

  const [activeChapterIndex, setActiveChapterIndex] =
    useState(initialChapterIdx);
  const [studyData, setStudyData] = useState(initialCachedData);
  const [activeSyllabusIndex, setActiveSyllabusIndex] = useState(() => {
    if (!initialCachedData?.has_unlocked_chapter) return 0;
    if (!initialCachedData.video_watched) return 0;
    const firstIncomplete = (initialCachedData.lessons || []).findIndex(
      (l) => !l.is_completed
    );
    return firstIncomplete >= 0 ? firstIncomplete + 1 : 0;
  });
  const [loading, setLoading] = useState(!initialCachedData);
  const [markingLesson, setMarkingLesson] = useState(false);
  const [error, setError] = useState("");
  const [completionBanner, setCompletionBanner] = useState("");

  const [hasScrolledToBottom, setHasScrolledToBottom] = useState(false);
  const lessonBottomRef = useRef(null);
  const tokenRef = useRef(token);

  useEffect(() => {
    tokenRef.current = token;
  }, [token]);

  useEffect(() => {
    document.title = "Guided Study - CRAFT";
  }, []);

  useEffect(() => {
    const incomingIdx = selectedChapter?.chapter_index || null;
    if (incomingIdx && incomingIdx !== activeChapterIndex) {
      setActiveChapterIndex(incomingIdx);
    }
  }, [selectedChapter?.chapter_index, activeChapterIndex]);

  useEffect(() => {
    let mounted = true;
    if (!token) return;

    const cacheKey = getOverviewCacheKey(token, activeChapterIndex);
    const cached = STUDY_OVERVIEW_CACHE.get(cacheKey);

    if (cached) {
      setStudyData(cached);
      setLoading(false);
    } else {
      setLoading(true);
    }

    setError("");
    setCompletionBanner("");

    fetchStudyOverviewDeduplicated(token, activeChapterIndex)
      .then((data) => {
        if (!mounted) return;
        setStudyData(data);

        if (data.has_unlocked_chapter) {
          if (!activeChapterIndex && data.chapter_index) {
            setActiveChapterIndex(data.chapter_index);
          }

          if (!cached) {
            if (!data.video_watched) {
              setActiveSyllabusIndex(0);
            } else {
              const firstIncompleteTheoryIdx = (data.lessons || []).findIndex(
                (l) => !l.is_completed
              );
              setActiveSyllabusIndex(
                firstIncompleteTheoryIdx >= 0 ? firstIncompleteTheoryIdx + 1 : 0
              );
            }
          }
        }
      })
      .catch((err) => {
        if (mounted && !cached) {
          setError(err.message);
          setStudyData(null);
        }
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });

    return () => {
      mounted = false;
    };
  }, [token, activeChapterIndex]);

  const chapterVideoInfo = useMemo(() => {
    if (!studyData?.chapter_index) return null;
    return getChapterVideo(studyData.chapter_index, studyData.chapter_title);
  }, [studyData?.chapter_index, studyData?.chapter_title]);

  const syllabusItems = useMemo(() => {
    if (!studyData?.has_unlocked_chapter) return [];

    const items = [
      {
        type: "video",
        id: "chapter_video",
        itemNumber: 1,
        title: `Video Lecture: ${
          chapterVideoInfo?.title || studyData.chapter_title
        }`,
        subtitle: "Video Lecture",
        is_completed: Boolean(studyData.video_watched),
      },
    ];

    (studyData.lessons || []).forEach((lesson, idx) => {
      const resolvedTitle =
        lesson.title || lesson.lesson_title || `Sub-Lesson ${idx + 1}`;
      items.push({
        type: "theory",
        id: lesson.lesson_id,
        itemNumber: idx + 2,
        title: resolvedTitle,
        subtitle: `~${lesson.estimated_minutes || 4} min read`,
        is_completed: Boolean(lesson.is_completed),
        lesson: {
          ...lesson,
          title: resolvedTitle,
        },
      });
    });

    return items;
  }, [studyData, chapterVideoInfo]);

  const activeItem = useMemo(() => {
    if (!syllabusItems.length) return null;
    return syllabusItems[activeSyllabusIndex] || syllabusItems[0];
  }, [syllabusItems, activeSyllabusIndex]);

  const currentTheoryLesson =
    activeItem?.type === "theory" ? activeItem.lesson : null;

  const sectionReferenceMap = useMemo(() => {
    if (!currentTheoryLesson) return [];
    return mapReferencesToSections(
      currentTheoryLesson.sections || [],
      currentTheoryLesson.references || []
    );
  }, [currentTheoryLesson]);

  const maxUnlockedSyllabusIndex = useMemo(() => {
    if (!syllabusItems.length) return 0;
    const firstIncomplete = syllabusItems.findIndex((item) => !item.is_completed);
    return firstIncomplete === -1 ? syllabusItems.length - 1 : firstIncomplete;
  }, [syllabusItems]);

  const completedSyllabusCount = useMemo(
    () => syllabusItems.filter((item) => item.is_completed).length,
    [syllabusItems]
  );

  const totalSyllabusItems = syllabusItems.length;

  const progressPercent = useMemo(() => {
    if (!totalSyllabusItems) return 0;
    return completedSyllabusCount >= totalSyllabusItems
      ? 100
      : Math.round((completedSyllabusCount / totalSyllabusItems) * 100);
  }, [completedSyllabusCount, totalSyllabusItems]);

  const isChapterComplete =
    totalSyllabusItems > 0 && completedSyllabusCount >= totalSyllabusItems;

  useEffect(() => {
    setHasScrolledToBottom(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [activeItem?.id, activeItem?.is_completed]);

  useEffect(() => {
    if (!currentTheoryLesson || currentTheoryLesson.is_completed) return;

    const checkScrollCompletion = () => {
      if (!lessonBottomRef.current) return;
      const rect = lessonBottomRef.current.getBoundingClientRect();
      if (rect.top <= window.innerHeight + 40) {
        setHasScrolledToBottom(true);
      }
    };

    const initialTimer = setTimeout(checkScrollCompletion, 150);
    window.addEventListener("scroll", checkScrollCompletion, { passive: true });
    window.addEventListener("resize", checkScrollCompletion);

    return () => {
      clearTimeout(initialTimer);
      window.removeEventListener("scroll", checkScrollCompletion);
      window.removeEventListener("resize", checkScrollCompletion);
    };
  }, [currentTheoryLesson]);

  const handleChapterVideoCredited = useCallback(async () => {
    if (!studyData?.chapter_index || !tokenRef.current) return;
    const chIdx = studyData.chapter_index;
    const totalLessonsCount = studyData.lessons?.length || 0;
    const completedLessonsCount = studyData.completed_count || 0;
    const allDoneNow = completedLessonsCount >= totalLessonsCount;

    const applyVideoUpdate = (prev) => {
      if (!prev || prev.chapter_index !== chIdx) return prev;
      const totalItems = 1 + (prev.lessons?.length || 0);
      const doneItems = 1 + (prev.completed_count || 0);
      const nextProgress =
        totalItems > 0 ? Math.round((doneItems / totalItems) * 100) : 100;

      return {
        ...prev,
        video_watched: true,
        study_progress: nextProgress,
        study_gate_passed: nextProgress === 100,
      };
    };

    setStudyData(applyVideoUpdate);
    updateCachedOverview(tokenRef.current, chIdx, applyVideoUpdate);

    if (allDoneNow) {
      setCompletionBanner(
        "Chapter Completed! You can now practice in the C++ Workspace or take the Chapter Assessment."
      );
    }

    try {
      const res = await markChapterVideoWatched(tokenRef.current, chIdx);
      if (res?.study_progress !== undefined) {
        const applyServerSync = (prev) =>
          prev && prev.chapter_index === chIdx
            ? {
                ...prev,
                video_watched: true,
                study_progress: res.study_progress,
                study_gate_passed: Boolean(res.study_gate_passed),
              }
            : prev;
        setStudyData(applyServerSync);
        updateCachedOverview(tokenRef.current, chIdx, applyServerSync);
      }
    } catch {
      // Complete-lesson also persists video_watched if needed
    }
  }, [
    studyData?.chapter_index,
    studyData?.lessons?.length,
    studyData?.completed_count,
  ]);

  const unlockedChapters = studyData?.unlocked_chapters || [];
  const isLastSyllabusItem =
    totalSyllabusItems > 0 && activeSyllabusIndex >= totalSyllabusItems - 1;

  const nextUnlockedChapter = useMemo(() => {
    if (!studyData?.chapter_index) return null;
    return (
      unlockedChapters.find(
        (c) => c.chapter_index === studyData.chapter_index + 1
      ) || null
    );
  }, [unlockedChapters, studyData?.chapter_index]);

  const canMarkAsRead =
    Boolean(currentTheoryLesson) &&
    !currentTheoryLesson.is_completed &&
    hasScrolledToBottom;

  const canAdvanceNext = useMemo(() => {
    if (!activeItem || !activeItem.is_completed) return false;
    if (!isLastSyllabusItem) return true;
    return isChapterComplete && (studyData?.chapter_index || 17) < 17;
  }, [activeItem, isLastSyllabusItem, isChapterComplete, studyData?.chapter_index]);

  const nextActionLabel = useMemo(() => {
    if (!isLastSyllabusItem) {
      return "Next Lesson →";
    }
    const chIdx = studyData?.chapter_index || 1;
    if (chIdx >= 17) {
      return "All 17 Chapters Completed ✓";
    }
    if (nextUnlockedChapter) {
      return `Next Chapter (Ch ${chIdx + 1}) →`;
    }
    return `Proceed to Ch ${chIdx} Assessment →`;
  }, [isLastSyllabusItem, studyData?.chapter_index, nextUnlockedChapter]);

  const handleNextLessonOrChapterClick = () => {
    if (!canAdvanceNext) return;

    if (!isLastSyllabusItem) {
      setActiveSyllabusIndex((prev) =>
        Math.min(totalSyllabusItems - 1, prev + 1)
      );
      return;
    }

    if (nextUnlockedChapter) {
      setActiveSyllabusIndex(0);
      setActiveChapterIndex(nextUnlockedChapter.chapter_index);
      if (onSelectChapter) {
        onSelectChapter(nextUnlockedChapter);
      }
    } else if (onNavigate) {
      onNavigate("assessments");
    }
  };

  const handleChapterSwitch = (e) => {
    const nextIdx = Number(e.target.value);
    if (!nextIdx) return;
    setActiveSyllabusIndex(0);
    setActiveChapterIndex(nextIdx);
    const matched = unlockedChapters.find((c) => c.chapter_index === nextIdx);
    if (matched && onSelectChapter) {
      onSelectChapter(matched);
    }
  };

  const handleAskCraftAboutLesson = () => {
    if (!currentTheoryLesson || !onAskAboutTopic) return;
    onAskAboutTopic(
      `Explain ${currentTheoryLesson.title} in C++ with a clear example.`
    );
  };

  const handleMarkAsRead = async () => {
    if (
      !studyData ||
      !currentTheoryLesson ||
      !canMarkAsRead ||
      markingLesson
    )
      return;

    setMarkingLesson(true);
    setError("");
    setCompletionBanner("");

    try {
      const updated = await completeStudyLesson(
        token,
        studyData.chapter_index,
        currentTheoryLesson.lesson_id,
        0,
        Boolean(studyData.video_watched)
      );

      const completedSet = new Set(updated.completed_lessons || []);
      const videoDone = Boolean(updated.video_watched || studyData.video_watched);

      const applyLessonUpdate = (prev) => {
        if (!prev) return prev;
        const updatedLessons = prev.lessons.map((lesson) => ({
          ...lesson,
          is_completed: completedSet.has(lesson.lesson_id),
        }));
        const chapterAllDone =
          videoDone && completedSet.size >= updatedLessons.length;

        return {
          ...prev,
          video_watched: videoDone,
          study_progress: updated.study_progress,
          study_gate_passed: chapterAllDone,
          completed_count: updated.completed_count,
          completed_lessons: updated.completed_lessons,
          lessons: updatedLessons,
        };
      };

      setStudyData(applyLessonUpdate);
      updateCachedOverview(token, studyData.chapter_index, applyLessonUpdate);

      if (videoDone && completedSet.size >= studyData.lessons.length) {
        setCompletionBanner(
          "Chapter Completed! You can now practice in the C++ Workspace or take the Chapter Assessment."
        );
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setMarkingLesson(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-center text-xs font-medium text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading personalized study lessons...
        </div>
      </div>
    );
  }

  if (studyData && !studyData.has_unlocked_chapter) {
    return (
      <div className="mx-auto w-full max-w-4xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#2563EB]/40 bg-[#EFF6FF] p-6 sm:p-8 dark:border-blue-800 dark:bg-blue-950/30">
          <span className="rounded bg-[#2563EB] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
            Guided Study Locked
          </span>
          <h1 className="mt-3 text-xl font-bold text-[#0F172A] dark:text-white">
            Unlock Chapter 1 to Begin Guided Study
          </h1>
          <p className="mt-2 text-xs leading-relaxed text-[#475569] dark:text-slate-300">
            Open the Curriculum Roadmap to unlock Chapter 1 (Variables and data types) and begin your personalized C++ study path.
          </p>
          {onNavigate && (
            <button
              type="button"
              onClick={() => onNavigate("curriculum")}
              className="mt-5 rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
            >
              Go to Curriculum Roadmap
            </button>
          )}
        </div>
      </div>
    );
  }

  const isCodeFirst = (currentTheoryLesson?.explanation_style || "").includes("code");

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Top Chapter Progress Header */}
      {studyData?.has_unlocked_chapter && (
        <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-[#EFF6FF] px-2.5 py-0.5 text-[11px] font-semibold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                  {studyData.track === "OOP"
                    ? "Object-Oriented Programming"
                    : "Programming Fundamentals"}
                </span>
                {studyData.adaptive_tier && (
                  <span className="rounded bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold capitalize text-[#475569] dark:bg-slate-800 dark:text-slate-300">
                    {studyData.adaptive_tier} Tier
                  </span>
                )}
                <span
                  className={`rounded px-2.5 py-0.5 text-[11px] font-semibold ${
                    isChapterComplete
                      ? "bg-emerald-50 text-[#16A34A] dark:bg-emerald-950/50 dark:text-emerald-400"
                      : "bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-400"
                  }`}
                >
                  {isChapterComplete ? "Chapter Completed" : "In Progress"}
                </span>
              </div>

              <h1 className="mt-2 text-xl font-bold tracking-tight text-[#0F172A] sm:text-2xl dark:text-white">
                Chapter {studyData.chapter_index}: {studyData.chapter_title}
              </h1>
            </div>

            {unlockedChapters.length > 1 && (
              <div className="w-full sm:w-72">
                <label
                  htmlFor="study-chapter-switcher"
                  className="block text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400"
                >
                  Switch Unlocked Chapter
                </label>
                <select
                  id="study-chapter-switcher"
                  value={activeChapterIndex || ""}
                  onChange={handleChapterSwitch}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-xs font-medium text-[#0F172A] focus:border-[#2563EB] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-white dark:focus:border-blue-500 dark:focus:bg-slate-950"
                >
                  {unlockedChapters.map((ch) => (
                    <option key={ch.chapter_index} value={ch.chapter_index}>
                      Chapter {ch.chapter_index}: {ch.chapter_key}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {/* Chapter Progress Bar */}
          <div className="mt-5 border-t border-[#E2E8F0] pt-4 dark:border-slate-800">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-[#0F172A] dark:text-slate-200">
                Chapter Progress: {completedSyllabusCount} of {totalSyllabusItems} Lessons Completed
              </span>
              <span className="font-mono font-bold text-[#2563EB] dark:text-blue-400">
                {progressPercent}%
              </span>
            </div>

            <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-[#E2E8F0] dark:bg-slate-800">
              <div
                className={`h-full transition-all duration-300 ${
                  isChapterComplete ? "bg-[#16A34A]" : "bg-[#2563EB]"
                }`}
                style={{ width: `${progressPercent}%` }}
              />
            </div>

            {isChapterComplete ? (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-emerald-200 bg-emerald-50/80 p-3.5 dark:border-emerald-900/60 dark:bg-emerald-950/30">
                <p className="text-xs font-semibold text-[#16A34A] dark:text-emerald-400">
                  Chapter video and all reading lessons completed! Practice in the C++ Workspace or take the Chapter Assessment.
                </p>
                <div className="flex flex-wrap items-center gap-2.5">
                  {onNavigate && (
                    <button
                      type="button"
                      onClick={() => onNavigate("workspace")}
                      className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500"
                    >
                      Open C++ Workspace
                    </button>
                  )}
                  {onNavigate && (
                    <button
                      type="button"
                      onClick={() => onNavigate("assessments")}
                      className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      Proceed to Chapter Assessment
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[#475569] dark:text-slate-400">
                <span>
                  Complete the video lecture first, then read each sub-lesson sequentially to unlock the next lesson.
                </span>
                {onNavigate && (
                  <button
                    type="button"
                    onClick={() => onNavigate("workspace")}
                    className="font-semibold text-[#2563EB] hover:underline dark:text-blue-400"
                  >
                    Open C++ Practice Workspace &rarr;
                  </button>
                )}
              </div>
            )}
          </div>
        </section>
      )}

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {error}
        </div>
      )}

      {completionBanner && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 p-4 text-xs font-semibold text-[#16A34A] dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-400">
          {completionBanner}
        </div>
      )}

      {/* Main Two-Column Udemy-Style Study Workspace */}
      {studyData?.has_unlocked_chapter && activeItem && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Left Sidebar: Video Lecture + Sequential Theory Sub-Lessons */}
          <aside className="lg:col-span-4">
            <div className="rounded-md border border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3 dark:border-slate-800">
                <h2 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                  Chapter Syllabus ({totalSyllabusItems} Lessons)
                </h2>
                <span className="text-[11px] font-medium text-[#64748B] dark:text-slate-400">
                  {completedSyllabusCount}/{totalSyllabusItems} Done
                </span>
              </div>

              <div className="mt-3 space-y-2">
                {syllabusItems.map((item, idx) => {
                  const isSelected = idx === activeSyllabusIndex;
                  const isLockedAhead =
                    idx > maxUnlockedSyllabusIndex && !item.is_completed;

                  return (
                    <button
                      key={item.id}
                      type="button"
                      disabled={isLockedAhead}
                      onClick={() => !isLockedAhead && setActiveSyllabusIndex(idx)}
                      className={`flex w-full items-start gap-3 rounded-md border p-3 text-left transition-colors ${
                        isLockedAhead
                          ? "cursor-not-allowed border-transparent bg-[#F8FAFC]/60 opacity-60 dark:bg-slate-950/40"
                          : isSelected
                          ? "border-[#2563EB] bg-[#EFF6FF] dark:border-blue-500 dark:bg-blue-950/40"
                          : "border-transparent bg-[#F8FAFC] hover:border-[#E2E8F0] hover:bg-white dark:bg-slate-950/70 dark:hover:border-slate-800 dark:hover:bg-slate-950"
                      }`}
                    >
                      <span
                        className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${
                          item.is_completed
                            ? "bg-[#16A34A] text-white"
                            : isLockedAhead
                            ? "border border-[#CBD5E1] bg-slate-100 text-[#94A3B8] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-600"
                            : isSelected
                            ? "bg-[#2563EB] text-white"
                            : "border border-[#CBD5E1] bg-white text-[#475569] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400"
                        }`}
                      >
                        {item.is_completed ? "✓" : isLockedAhead ? "🔒" : item.itemNumber}
                      </span>

                      <div className="min-w-0 flex-1">
                        <p
                          className={`text-xs font-semibold leading-snug ${
                            isSelected
                              ? "text-[#2563EB] dark:text-blue-400"
                              : "text-[#0F172A] dark:text-slate-200"
                          }`}
                        >
                          {item.title}
                        </p>
                        <p className="mt-1 text-[10px] text-[#64748B] dark:text-slate-400">
                          {item.subtitle}
                          {item.is_completed
                            ? " • Completed"
                            : isLockedAhead
                            ? " • Complete previous lesson first"
                            : ""}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </aside>

          {/* Right Main Panel: Either Video Lesson OR Theory Sub-Lesson */}
          <article className="lg:col-span-8">
            {activeItem.type === "video" && chapterVideoInfo ? (
              <VideoLectureView
                chapterIndex={studyData.chapter_index}
                chapterTitle={studyData.chapter_title}
                videoInfo={chapterVideoInfo}
                videoWatched={Boolean(studyData.video_watched)}
                onVideoCredited={handleChapterVideoCredited}
                canAdvance={canAdvanceNext}
                nextButtonLabel={nextActionLabel}
                onNextClick={handleNextLessonOrChapterClick}
              />
            ) : (
              currentTheoryLesson && (
                <div className="rounded-md border border-[#E2E8F0] bg-white p-6 sm:p-7 dark:border-slate-800 dark:bg-slate-900">
                  {/* Top Theory Lesson Header */}
                  <div className="flex flex-col justify-between gap-4 border-b border-[#E2E8F0] pb-4 dark:border-slate-800">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold text-[#64748B] dark:text-slate-400">
                          <span>
                            Lesson {activeItem.itemNumber} of {totalSyllabusItems}
                          </span>
                          <span>•</span>
                          <span>~{currentTheoryLesson.estimated_minutes || 4} min read</span>
                          <span>•</span>
                          <span className="capitalize text-[#2563EB] dark:text-blue-400">
                            {(currentTheoryLesson.explanation_style || "step_by_step").replace(
                              /_/g,
                              " "
                            )}{" "}
                            •{" "}
                            {(currentTheoryLesson.learning_pace || "moderate").replace(
                              /_/g,
                              " "
                            )}{" "}
                            pace
                          </span>
                        </div>
                        <h2 className="mt-1.5 text-lg font-bold text-[#0F172A] sm:text-xl dark:text-white">
                          {currentTheoryLesson.title}
                        </h2>
                      </div>

                      {/* Top-Right Controls: Ask CRAFT + Mark as Read (converts directly into Next Lesson) */}
                      <div className="flex shrink-0 flex-col items-start sm:items-end">
                        <div className="flex flex-wrap items-center gap-2">
                          {onAskAboutTopic && (
                            <button
                              type="button"
                              onClick={handleAskCraftAboutLesson}
                              className="rounded-md border border-[#2563EB]/40 bg-[#EFF6FF] px-3 py-2 text-xs font-semibold text-[#2563EB] transition-colors hover:bg-blue-100 dark:border-blue-800 dark:bg-blue-950/50 dark:text-blue-400 dark:hover:bg-blue-950"
                            >
                              Ask CRAFT About This Lesson
                            </button>
                          )}

                          {currentTheoryLesson.is_completed ? (
                            <button
                              type="button"
                              disabled={!canAdvanceNext}
                              onClick={handleNextLessonOrChapterClick}
                              className={`rounded-md px-4 py-2 text-xs font-semibold text-white transition-colors ${
                                canAdvanceNext && isLastSyllabusItem
                                  ? "bg-[#16A34A] hover:bg-emerald-700"
                                  : "bg-[#2563EB] hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
                              }`}
                            >
                              {nextActionLabel}
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={!canMarkAsRead || markingLesson}
                              onClick={handleMarkAsRead}
                              className={`rounded-md px-4 py-2 text-xs font-semibold text-white transition-colors ${
                                canMarkAsRead
                                  ? "bg-[#2563EB] hover:bg-[#1D4ED8]"
                                  : "cursor-not-allowed bg-slate-400 dark:bg-slate-700 dark:text-slate-400"
                              }`}
                            >
                              {markingLesson ? "Saving..." : "Mark as Read"}
                            </button>
                          )}
                        </div>

                        {!currentTheoryLesson.is_completed && !canMarkAsRead && (
                          <span className="mt-1.5 text-[11px] font-medium text-[#64748B] dark:text-slate-400">
                            Scroll to bottom of lesson to unlock
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Adaptive Intro Banner */}
                  {currentTheoryLesson.adaptive_intro && (
                    <div className="mt-4 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-xs text-[#475569] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300">
                      {renderFormattedText(currentTheoryLesson.adaptive_intro)}
                    </div>
                  )}

                  {/* Code-First Ordering */}
                  {isCodeFirst && currentTheoryLesson.code_examples?.length > 0 && (
                    <div className="mt-6 space-y-3">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                        C++ Code Implementation
                      </h3>
                      {currentTheoryLesson.code_examples.map((blk, cIdx) => (
                        <CodeOrOutputCard
                          key={cIdx}
                          block={blk}
                          index={cIdx}
                          onOpenInWorkspace={onOpenInWorkspace}
                        />
                      ))}
                    </div>
                  )}

                  {/* Section 1: Structured Concept Explanation with Inline Topic References & Embedded Code Cards */}
                  <div className="mt-6 space-y-5">
                    {currentTheoryLesson.sections?.map((sec, sIdx) => {
                      const matchedRefs = sectionReferenceMap[sIdx] || [];
                      const paragraphs = sec.paragraphs || [];

                      const renderInlineRefLinks = () =>
                        matchedRefs.length > 0 ? (
                          <span className="ml-1.5 inline text-xs font-medium text-[#64748B] dark:text-slate-400">
                            For more details:{" "}
                            {matchedRefs.map((ref, rIdx) => (
                              <React.Fragment key={rIdx}>
                                {rIdx > 0 && ", "}
                                <a
                                  href={ref.source_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="font-semibold text-[#2563EB] underline decoration-[#2563EB]/40 underline-offset-2 hover:text-[#1D4ED8] dark:text-blue-400"
                                >
                                  {ref.topicName} &rarr;
                                </a>
                              </React.Fragment>
                            ))}
                          </span>
                        ) : null;

                      return (
                        <div key={sIdx} className="space-y-3">
                          <h3 className="text-base font-bold text-[#0F172A] dark:text-white">
                            {sIdx + 1}. {renderFormattedText(sec.heading)}
                          </h3>

                          {paragraphs.map((para, pIdx) => {
                            const isLastPara = pIdx === paragraphs.length - 1;
                            const segments = parseParagraphSegments(para);
                            const lastTextSegIdx = segments.reduce(
                              (acc, seg, idx) => (seg.type === "text" ? idx : acc),
                              -1
                            );

                            return (
                              <React.Fragment key={pIdx}>
                                {segments.map((seg, segIdx) => {
                                  if (seg.type === "code_block") {
                                    return (
                                      <div key={segIdx} className="my-2">
                                        <CodeOrOutputCard
                                          block={seg.block}
                                          onOpenInWorkspace={onOpenInWorkspace}
                                        />
                                      </div>
                                    );
                                  }

                                  const attachRefHere =
                                    isLastPara && segIdx === lastTextSegIdx;

                                  return (
                                    <p
                                      key={segIdx}
                                      className="text-sm leading-relaxed text-[#0F172A] dark:text-slate-200"
                                    >
                                      {renderFormattedText(seg.text)}
                                      {attachRefHere && renderInlineRefLinks()}
                                    </p>
                                  );
                                })}

                                {isLastPara &&
                                  lastTextSegIdx === -1 &&
                                  matchedRefs.length > 0 && (
                                    <p className="text-xs font-medium text-[#64748B] dark:text-slate-400">
                                      {renderInlineRefLinks()}
                                    </p>
                                  )}
                              </React.Fragment>
                            );
                          })}

                          {paragraphs.length === 0 && matchedRefs.length > 0 && (
                            <p className="text-xs font-medium text-[#64748B] dark:text-slate-400">
                              {renderInlineRefLinks()}
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>

                  {/* Section 2: C++ Code Examples & Program Outputs */}
                  {!isCodeFirst && currentTheoryLesson.code_examples?.length > 0 && (
                    <div className="mt-6 space-y-3 border-t border-[#E2E8F0] pt-5 dark:border-slate-800">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                        C++ Code Examples &amp; Outputs
                      </h3>
                      {currentTheoryLesson.code_examples.map((blk, cIdx) => (
                        <CodeOrOutputCard
                          key={cIdx}
                          block={blk}
                          index={cIdx}
                          onOpenInWorkspace={onOpenInWorkspace}
                        />
                      ))}
                    </div>
                  )}

                  {/* Section 3: Key Rules & Takeaways Box */}
                  {currentTheoryLesson.key_takeaways?.length > 0 && (
                    <div className="mt-6 rounded-md border border-[#2563EB]/30 bg-[#EFF6FF]/70 p-4 dark:border-blue-900/60 dark:bg-blue-950/30">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-[#2563EB] dark:text-blue-400">
                        Key Rules &amp; Takeaways
                      </h3>
                      <ul className="mt-2.5 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-[#0F172A] dark:text-slate-200">
                        {currentTheoryLesson.key_takeaways.map((rule, rIdx) => (
                          <li key={rIdx}>{renderFormattedText(rule)}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Invisible Scroll-to-Bottom Sentinel */}
                  <div ref={lessonBottomRef} className="h-2 w-full" aria-hidden="true" />
                </div>
              )
            )}
          </article>
        </div>
      )}
    </div>
  );
}