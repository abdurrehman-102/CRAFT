// Externalized YouTube video configuration for CRAFT Chapters 1-17.
// Update any videoId or title here without touching StudyPage.jsx.

export const CHAPTER_VIDEOS = {
  1: {
    videoId: "zB9RI8_wExo",
    startSeconds: 0,
    endSeconds: null,
    title: "Variables & Fundamental Data Types in C++",
  },
  2: {
    videoId: "qEgCT87KOfc",
    startSeconds: 0,
    endSeconds: null,
    title: "Conditions, Branches & Control Flow in C++",
  },
  3: {
    videoId: "_1AwR-un4Hk",
    startSeconds: 0,
    endSeconds: null,
    title: "For Loops, While Loops & Iteration in C++",
  },
  4: {
    videoId: "V9zuox47zr0",
    startSeconds: 0,
    endSeconds: null,
    title: "Functions, Parameters & Return Values in C++",
  },
  5: {
    videoId: "ENDaJi08jCU",
    startSeconds: 0,
    endSeconds: null,
    title: "Arrays & Memory Layout in C++",
  },
  6: {
    videoId: "ijIxcB9qjaU",
    startSeconds: 0,
    endSeconds: null,
    title: "How Strings Work in C++ (std::string)",
  },
  7: {
    videoId: "DTxHyVn0ODg",
    startSeconds: 0,
    endSeconds: null,
    title: "Pointers & Memory Addresses in C++",
  },
  8: {
    videoId: "NUZdUSqsCs4",
    startSeconds: 0,
    endSeconds: null,
    title: "Dynamic Memory Allocation (The new Keyword) in C++",
  },
  9: {
    videoId: "ObUUe9ujYoY",
    startSeconds: 0,
    endSeconds: null,
    title: "Structs & User-Defined Data Types in C++",
  },
  10: {
    videoId: "2BP8NhxjrO0",
    startSeconds: 0,
    endSeconds: null,
    title: "Classes, Objects & Encapsulation in C++",
  },
  11: {
    videoId: "X8nYM8wdNRE",
    startSeconds: 0,
    endSeconds: null,
    title: "Inheritance (Base & Derived Classes) in C++",
  },
  12: {
    videoId: "oIV2KchSyGQ",
    startSeconds: 0,
    endSeconds: null,
    title: "Polymorphism & Virtual Functions in C++",
  },
  13: {
    videoId: "I-hZkUa9mIs",
    startSeconds: 0,
    endSeconds: null,
    title: "Templates & Generic Programming in C++",
  },
  14: {
    videoId: "PocJ5jXv8No",
    startSeconds: 0,
    endSeconds: null,
    title: "Standard Template Library (std::vector) in C++",
  },
  15: {
    videoId: "kjEhqgmEiWY",
    startSeconds: 0,
    endSeconds: null,
    title: "Exception Handling (try, catch & throw) in C++",
  },
  16: {
    videoId: "EaHFhms_Shw",
    startSeconds: 0,
    endSeconds: null,
    title: "File Handling & I/O Streams (fstream) in C++",
  },
  17: {
    videoId: "0ebzPwixrJA",
    startSeconds: 0,
    endSeconds: null,
    title: "Debugging C++ Code & Fixing Common Errors",
  },
};

export function getChapterVideo(chapterIndex, chapterTitle = "") {
  const entry = CHAPTER_VIDEOS[Number(chapterIndex)];
  if (entry) {
    return {
      ...entry,
      youtubeUrl: `https://www.youtube.com/watch?v=${entry.videoId}`,
    };
  }

  return {
    videoId: "zB9RI8_wExo",
    startSeconds: 0,
    endSeconds: null,
    title: chapterTitle || `Chapter ${chapterIndex} Lecture`,
    youtubeUrl: "https://www.youtube.com/watch?v=zB9RI8_wExo",
  };
}