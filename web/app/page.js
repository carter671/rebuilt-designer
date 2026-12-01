"use client";

import { useEffect } from "react";
import { getToken } from "../lib/api";

export default function Home() {
  useEffect(() => {
    window.location.replace(getToken() ? "/board" : "/login");
  }, []);
  return <p className="boot">Opening Rebuilt Designer…</p>;
}
