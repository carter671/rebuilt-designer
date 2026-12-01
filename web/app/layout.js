import "./globals.css";

export const metadata = {
  title: "Rebuilt Designer",
  description: "Plans, takeoffs, and quotes for residential contractors.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
