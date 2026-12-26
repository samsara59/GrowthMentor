const api = typeof wx !== "undefined" ? wx : tt;
const {packet, record} = require("./protocol");
const endpoint = require("./endpoint");
const storage = "gm.local.capture.v1";
Page({
  data: {host: endpoint.split("/")[2], notes: [], text: "", key: "", status: "", busy: false, blocked: false},
  onLoad() {
    try {
      const notes = api.getStorageSync(storage) || [];
      if (!Array.isArray(notes) || notes.some(i => !i || typeof i.text !== "string" ||
          !/^[a-f0-9]{32}$/.test(i.id))) throw Error();
      this.setData({notes});
    } catch (_) {
      this.setData({blocked:true, status:"无法读取本机记录，已停止写入。"});
    }
  },
  noteInput(e) { this.setData({text:e.detail.value}); },
  keyInput(e) { this.credential = e.detail.value; },
  onHide() { this.credential = ""; this.setData({key:""}); },
  save() {
    const text = this.data.text.trim();
    if (this.data.blocked || this.data.busy || !text) return;
    if (text.length > 4000 || this.data.notes.length >= 100)
      return this.setData({status:"每条最多 4000 字，每批最多 100 条。"});
    try {
      const notes = [...this.data.notes, record(text)];
      api.setStorageSync(storage, notes);
      this.setData({notes, text:"", status:"已保存到本机。"});
    } catch (_) { this.setData({status:"本机保存失败，请保留原文。"}); }
  },
  upload() {
    if (this.data.busy || !this.data.notes.length) return;
    const failed = () => this.setData({busy:false, status:"同步未确认，记录已保留，可重试。"});
    try {
      const data = packet(JSON.parse(this.credential), this.data.notes);
      this.credential = "";
      this.setData({busy:true, key:""});
      api.request({
        method:"POST", url:endpoint, data:JSON.stringify(data),
        header:{"content-type":"application/json"},
        fail:failed,
        success:({statusCode,data:reply}) => {
          if (statusCode !== 200 || !reply || reply.received !== data.signature) return failed();
          try {
            api.setStorageSync(storage, []);
            this.setData({notes:[], busy:false, status:"工作台已接收，请在桌面审核。"});
          } catch (_) { failed(); }
        }
      });
    } catch (_) { failed(); }
  }
});
