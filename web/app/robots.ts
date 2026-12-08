import type { MetadataRoute } from "next";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/api/", "/ir/", "/conta", "/alertas", "/entrar", "/cadastro", "/fontes"] },
    sitemap: "https://www.faroldoleilao.com.br/sitemap.xml",
  };
}
