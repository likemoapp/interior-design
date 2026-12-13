export default { poweredByHeader:false, devIndicators:false,
  async rewrites(){return [{source:'/studio-api/:path*',destination:'http://127.0.0.1:48211/:path*'}]}
}
