window.CLOUD = {
  ...window.RUNTIME,
  apiBase: "/portal",
  gateway: ["webcoding.live","www.webcoding.live"].includes(location.hostname) ? "https://api.webcoding.live" : "",
  routes: {
    auth: "/auth",
    logout: "/logout",
    me: "/me",
    history: "/history",
    orders: "/orders",
    checkout: "/checkout",
    key: "/key",
    remove: "/remove",
    "v1/messages": "/v1/messages",
  },
};
