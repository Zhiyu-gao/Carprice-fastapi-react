import { Alert, Card, Table, Tag, Button, Space, message, Modal, Form, Input, Typography, Row, Col, Statistic, Switch, Checkbox, Steps, Divider, Upload, Slider } from "antd";
import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { api, getErrorMessage } from "../api/client";
import { getToken } from "../auth/token";
import {
  PlayCircleOutlined,
  PauseCircleOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  ClockCircleOutlined,
  FileTextOutlined,
  ReloadOutlined,
  BugOutlined,
  DeleteOutlined,
  LoginOutlined,
  UploadOutlined,
} from "@ant-design/icons";

const { Title, Text } = Typography;

interface CrawlerTask {
  id: string;
  name: string;
  status: "pending" | "running" | "success" | "failed" | "canceled";
  created_at: string;
  updated_at: string;
  city_name: string;
  city_code: string;
  log_url?: string;
  write_local_db?: boolean;
  write_cloud_db?: boolean;
  headless?: boolean;
  use_cookie_pool?: boolean;
  cookie_pool_dir?: string;
}

interface CookiePoolStats {
  pool_dir: string;
  active_count: number;
  expired_count: number;
  total_count: number;
  invalid_count: number;
  active_files?: string[];
  expired_files?: string[];
  invalid_files?: string[];
}

interface CookieHealthItem {
  file: string;
  updated_at: string;
  age_hours: number;
  cookie_count: number;
  checked_at: string;
  status: "valid" | "expired" | "invalid_format" | "error" | "blocked" | "unverified";
  message: string;
  http_status?: number | null;
  final_url?: string | null;
  body_bytes?: number | null;
  expires_at?: string | null;
  days_remaining?: number | null;
  expiring_soon: boolean;
  moved_to?: string | null;
}

interface CookiePoolHealth extends CookiePoolStats {
  checked_at: string;
  status: "empty" | "healthy" | "expiring_soon" | "invalid";
  message: string;
  valid_count: number;
  failed_count: number;
  expiring_soon_count: number;
  expiring_days: number;
  check_interval_hours: number;
  next_check_at: string;
  cookies: CookieHealthItem[];
}

type CityOption = { label: string; value: string };
type CityGroup = { key: string; title: string; cities: string[] };
type RawCityItem = { raw: string; norm: string; adcode: string };
type StartCrawlerFormValues = {
  city_names?: string[];
  start_page?: number;
  end_page?: number;
  write_local_db?: boolean;
  write_cloud_db?: boolean;
  headless?: boolean;
  use_cookie_pool?: boolean;
  cookie_pool_dir?: string;
};

const CITY_GROUPS: CityGroup[] = [
  { key: "HOT", title: "热门", cities: ["北京", "上海", "广州", "深圳", "重庆", "天津", "成都", "杭州", "武汉", "苏州", "西安", "南京"] },
  { key: "A", title: "A", cities: ["阿拉善", "鞍山", "安庆", "安阳", "阿坝", "安顺", "阿里", "安康", "阿克苏", "阿勒泰", "阿拉尔", "澳门"] },
  { key: "B", title: "B", cities: ["北京", "保定", "包头", "巴彦淖尔", "本溪", "白山", "白城", "蚌埠", "亳州", "滨州", "北海", "百色", "白沙", "保亭", "巴中", "毕节", "保山", "宝鸡", "白银", "博尔塔拉", "巴音郭楞", "北屯"] },
  { key: "C", title: "C", cities: ["承德", "沧州", "长治", "赤峰", "朝阳", "长春", "常州", "滁州", "池州", "长沙", "常德", "郴州", "潮州", "崇左", "澄迈", "昌江", "重庆", "成都", "楚雄", "昌都", "昌吉"] },
  { key: "D", title: "D", cities: ["定安", "大同", "大连", "丹东", "大庆", "大兴安岭", "东营", "德州", "东莞", "儋州", "东方", "德阳", "达州", "大理", "德宏", "迪庆", "定西"] },
  { key: "E", title: "E", cities: ["鄂尔多斯", "鄂州", "恩施"] },
  { key: "F", title: "F", cities: ["抚顺", "阜新", "阜阳", "福州", "抚州", "佛山", "防城港"] },
  { key: "G", title: "G", cities: ["赣州", "广州", "桂林", "贵港", "广元", "广安", "甘孜", "贵阳", "甘南", "果洛", "固原", "高雄"] },
  { key: "H", title: "H", cities: ["邯郸", "衡水", "呼和浩特", "呼伦贝尔", "葫芦岛", "哈尔滨", "鹤岗", "黑河", "淮安", "杭州", "湖州", "合肥", "淮南", "淮北", "黄山", "菏泽", "鹤壁", "黄石", "黄冈", "衡阳", "怀化", "惠州", "河源", "贺州", "河池", "海口", "红河", "汉中", "海东", "海北", "黄南", "海南州", "海西", "哈密", "和田", "胡杨河"] },
  { key: "J", title: "J", cities: ["晋城", "晋中", "锦州", "吉林", "鸡西", "佳木斯", "嘉兴", "金华", "景德镇", "九江", "吉安", "济南", "济宁", "焦作", "济源", "荆门", "荆州", "江门", "揭阳", "嘉峪关", "金昌", "酒泉"] },
  { key: "K", title: "K", cities: ["开封", "昆明", "克拉玛依", "克孜勒苏", "喀什", "可克达拉", "昆玉"] },
  { key: "L", title: "L", cities: ["廊坊", "临汾", "吕梁", "辽阳", "辽源", "连云港", "丽水", "六安", "龙岩", "临沂", "聊城", "洛阳", "漯河", "娄底", "柳州", "来宾", "临高", "乐东", "陵水", "泸州", "乐山", "凉山", "六盘水", "丽江", "临沧", "拉萨", "林芝", "兰州", "陇南", "临夏"] },
  { key: "M", title: "M", cities: ["牡丹江", "马鞍山", "茂名", "梅州", "绵阳", "眉山"] },
  { key: "N", title: "N", cities: ["南京", "南通", "宁波", "南平", "宁德", "南昌", "南阳", "南宁", "内江", "南充", "怒江", "那曲"] },
  { key: "P", title: "P", cities: ["盘锦", "莆田", "萍乡", "平顶山", "濮阳", "攀枝花", "普洱", "平凉"] },
  { key: "Q", title: "Q", cities: ["秦皇岛", "齐齐哈尔", "七台河", "衢州", "泉州", "青岛", "潜江", "清远", "钦州", "琼中", "琼海", "黔西南", "黔东南", "黔南", "曲靖", "庆阳"] },
  { key: "R", title: "R", cities: ["日照", "日喀则"] },
  { key: "S", title: "S", cities: ["神农架", "石家庄", "朔州", "沈阳", "四平", "松原", "双鸭山", "绥化", "上海", "苏州", "宿迁", "绍兴", "宿州", "三明", "上饶", "三门峡", "商丘", "十堰", "随州", "邵阳", "韶关", "深圳", "汕头", "汕尾", "三亚", "三沙", "遂宁", "山南", "商洛", "石嘴山", "双河", "石河子"] },
  { key: "T", title: "T", cities: ["天津", "唐山", "太原", "通辽", "铁岭", "通化", "泰州", "台州", "铜陵", "泰安", "天门", "屯昌", "铜仁", "铜川", "天水", "吐鲁番", "塔城", "铁门关", "图木舒克", "台北"] },
  { key: "W", title: "W", cities: ["乌海", "乌兰察布", "无锡", "温州", "芜湖", "潍坊", "威海", "武汉", "梧州", "五指山", "文昌", "万宁", "文山", "渭南", "武威", "吴忠", "乌鲁木齐", "五家渠"] },
  { key: "X", title: "X", cities: ["邢台", "忻州", "兴安", "锡林郭勒", "徐州", "宣城", "厦门", "新余", "新乡", "许昌", "信阳", "襄阳", "孝感", "咸宁", "仙桃", "湘潭", "湘西", "西双版纳", "西安", "咸阳", "西宁", "香港"] },
  { key: "Y", title: "Y", cities: ["阳泉", "运城", "营口", "延边", "伊春", "盐城", "扬州", "鹰潭", "宜春", "烟台", "宜昌", "岳阳", "益阳", "永州", "阳江", "云浮", "玉林", "宜宾", "雅安", "玉溪", "延安", "榆林", "玉树", "银川", "伊犁"] },
  { key: "Z", title: "Z", cities: ["张家口", "镇江", "舟山", "漳州", "淄博", "枣庄", "郑州", "周口", "驻马店", "株洲", "张家界", "珠海", "湛江", "肇庆", "中山", "自贡", "资阳", "遵义", "昭通", "张掖", "中卫"] },
];

const cardStyle: React.CSSProperties = {
  background: "rgba(15, 23, 42, 0.6)",
  border: "1px solid rgba(148, 163, 184, 0.1)",
  borderRadius: 16,
  backdropFilter: "blur(12px)",
};

const gradientButtonStyle: React.CSSProperties = {
  background: "linear-gradient(135deg, #22d3ee 0%, #0ea5e9 100%)",
  border: "none",
  borderRadius: 8,
  height: 40,
  fontWeight: 600,
};

interface LoginCaptcha {
  image?: string;
  background?: string;
  piece?: string;
  width: number;
  height: number;
  main_width?: number;
  main_height?: number;
  piece_left?: number;
  piece_top?: number;
  piece_width?: number;
  piece_height?: number;
  max_drag: number;
}

export default function CrawlerTaskPage() {
  const [tasks, setTasks] = useState<CrawlerTask[]>([]);
  const [loading, setLoading] = useState(false);
  const [cookieStatsLoading, setCookieStatsLoading] = useState(false);
  const [cookiePoolStats, setCookiePoolStats] = useState<CookiePoolStats | null>(null);
  const [cookieHealth, setCookieHealth] = useState<CookiePoolHealth | null>(null);
  const [logModalOpen, setLogModalOpen] = useState(false);
  const [logText, setLogText] = useState("");
  const [logTitle, setLogTitle] = useState("");

  const [startModalOpen, setStartModalOpen] = useState(false);
  const [form] = Form.useForm<StartCrawlerFormValues>();
  const [loginModalOpen, setLoginModalOpen] = useState(false);
  const [loginStep, setLoginStep] = useState(0);
  const [loginPhone, setLoginPhone] = useState("");
  const [loginCode, setLoginCode] = useState("");
  const [loginSessionId, setLoginSessionId] = useState("");
  const [loginPhoneMasked, setLoginPhoneMasked] = useState("");
  const [loginSubmitting, setLoginSubmitting] = useState(false);
  const [loginTip, setLoginTip] = useState("");
  const [loginCaptcha, setLoginCaptcha] = useState<LoginCaptcha | null>(null);
  const [loginCaptchaDistance, setLoginCaptchaDistance] = useState(0);
  const [localLoginStarting, setLocalLoginStarting] = useState(false);
  const [localLoginHint, setLocalLoginHint] = useState("");
  const [legacyLoginVisible, setLegacyLoginVisible] = useState(false);
  const localLoginPollRef = useRef<number | null>(null);
  const [captchaDragging, setCaptchaDragging] = useState(false);
  const captchaDragRef = useRef<{
    pointerId: number;
    startX: number;
    startDistance: number;
    renderedWidth: number;
  } | null>(null);
  const [cookieImporting, setCookieImporting] = useState(false);
  const selectedCityNames: string[] = Form.useWatch("city_names", form) || [];
  const [cityKeyword, setCityKeyword] = useState("");
  const [cityOptions, setCityOptions] = useState<CityOption[]>([]);
  const selectedSet = new Set(selectedCityNames);
  const allSelected =
    cityOptions.length > 0 && cityOptions.every((opt) => selectedSet.has(opt.label));
  const hasAnySelected = cityOptions.some((opt) => selectedSet.has(opt.label));

  const statusConfig = {
    pending: { color: "#64748B", icon: <ClockCircleOutlined />, text: "排队中" },
    running: { color: "#22d3ee", icon: <PlayCircleOutlined />, text: "运行中" },
    success: { color: "#10b981", icon: <CheckCircleOutlined />, text: "成功" },
    failed: { color: "#ef4444", icon: <CloseCircleOutlined />, text: "失败" },
    canceled: { color: "#f59e0b", icon: <PauseCircleOutlined />, text: "已取消" },
  };

  const fetchTasks = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get("/crawl-tasks");
      setTasks(res.data || []);
    } catch (e: unknown) {
      message.error(getErrorMessage(e, "获取任务失败"));
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchCookieHealth = useCallback(async (probe: boolean, silent = false) => {
    if (!silent) {
      setCookieStatsLoading(true);
    }
    try {
      const res = await api.get("/crawl-tasks/cookie-pool/health", {
        params: { probe },
        timeout: 30000,
      });
      const data = (res.data || null) as CookiePoolHealth | null;
      setCookieHealth(data);
      if (data) {
        setCookiePoolStats(data);
      }
    } catch (e: unknown) {
      if (!silent) {
        message.error(getErrorMessage(e, "获取 Cookie 健康状态失败"));
      }
    } finally {
      if (!silent) {
        setCookieStatsLoading(false);
      }
    }
  }, []);

  const refreshAll = useCallback(() => {
    void fetchTasks();
    void fetchCookieHealth(false, true);
  }, [fetchCookieHealth, fetchTasks]);

  useEffect(() => {
    void fetchTasks();
    void fetchCookieHealth(true, true);
    // 后台自动探测不要过密，避免每 60 秒就向懂车帝发请求，也避免页面状态一直闪
    const timer = window.setInterval(() => {
      void fetchCookieHealth(true, true);
    }, 60 * 60 * 1000);
    return () => window.clearInterval(timer);
  }, [fetchCookieHealth, fetchTasks]);

  useEffect(() => {
    const hasActiveTask = tasks.some((task) =>
      task.status === "running" || task.status === "pending"
    );
    if (!hasActiveTask) return;

    // 任务运行期间只刷新任务列表，不重复刷新 Cookie 健康状态
    const timer = window.setInterval(() => {
      void fetchTasks();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [fetchTasks, tasks]);

  useEffect(() => {
    const normalizeName = (name: string) =>
      name
        .replace(/特别行政区/g, "")
        .replace(/自治区/g, "")
        .replace(/自治州/g, "")
        .replace(/地区/g, "")
        .replace(/盟/g, "")
        .replace(/市/g, "")
        .trim();

    const aliasToOfficial: Record<string, string[]> = {
      黔西南: ["黔西南布依族苗族"],
      黔东南: ["黔东南苗族侗族"],
      黔南: ["黔南布依族苗族"],
      克孜勒苏: ["克孜勒苏柯尔克孜"],
      海南州: ["海南藏族"],
      甘孜: ["甘孜藏族"],
      阿坝: ["阿坝藏族羌族"],
      凉山: ["凉山彝族"],
      湘西: ["湘西土家族苗族"],
      伊犁: ["伊犁哈萨克"],
      巴音郭楞: ["巴音郭楞蒙古"],
      博尔塔拉: ["博尔塔拉蒙古"],
      海西: ["海西蒙古族藏族"],
      海北: ["海北藏族"],
      黄南: ["黄南藏族"],
      临夏: ["临夏回族"],
      昌吉: ["昌吉回族"],
      恩施: ["恩施土家族苗族"],
      延边: ["延边朝鲜族"],
      德宏: ["德宏傣族景颇族"],
      怒江: ["怒江傈僳族"],
      红河: ["红河哈尼族彝族"],
      西双版纳: ["西双版纳傣族"],
      文山: ["文山壮族苗族"],
      楚雄: ["楚雄彝族"],
      大理: ["大理白族"],
    };

    const fetchCityOptions = async () => {
      try {
        const res = await fetch("/data/china.json");
        const geoJson = await res.json();
        const features = Array.isArray(geoJson?.features) ? geoJson.features : [];
        const rawItems: RawCityItem[] = features.map((feature: unknown) => {
          const featureRecord = feature as { properties?: Record<string, unknown> };
          const props = featureRecord?.properties || {};
          const name = String(props?.name || "");
          const adcode = String(props?.adcode || "");
          return {
            raw: name,
            norm: normalizeName(name),
            adcode,
          };
        });

        const orderedCityNames = Array.from(
          new Set(CITY_GROUPS.flatMap((group) => group.cities))
        );

        const options: CityOption[] = orderedCityNames.map((cityName) => {
          let matched =
            rawItems.find((item) => item.norm === cityName) ||
            rawItems.find((item) => item.raw.includes(cityName)) ||
            rawItems.find((item) => cityName.includes(item.norm));

          if (!matched && aliasToOfficial[cityName]) {
            matched = rawItems.find((item) =>
              aliasToOfficial[cityName].some((alias) => item.raw.includes(alias))
            );
          }

          if (!matched || !matched.adcode) {
            return { label: cityName, value: `MISSING:${cityName}` };
          }

          return { label: cityName, value: matched.adcode };
        });

        setCityOptions(options);
      } catch {
        const orderedCityNames = Array.from(
          new Set(CITY_GROUPS.flatMap((group) => group.cities))
        );
        setCityOptions(
          orderedCityNames.map((cityName) => ({
            label: cityName,
            value: `MISSING:${cityName}`,
          }))
        );
      }
    };

    fetchCityOptions();
  }, []);

  const viewLogs = async (task: CrawlerTask) => {
    try {
      const res = await api.get(`/crawl-tasks/${task.id}/log`);
      setLogTitle(`${task.name} — 日志`);
      setLogText(res.data?.log || "");
      setLogModalOpen(true);
    } catch (e: unknown) {
      message.error(getErrorMessage(e, "读取日志失败"));
    }
  };

  const cancelTask = async (task: CrawlerTask) => {
    try {
      await api.post(`/crawl-tasks/${task.id}/cancel`);
      message.success("任务已取消");
      refreshAll();
    } catch (e: unknown) {
      message.error(getErrorMessage(e, "取消失败"));
    }
  };

  const deleteTask = async (task: CrawlerTask) => {
    try {
      await api.delete(`/crawl-tasks/${task.id}`);
      message.success("任务已删除");
      refreshAll();
    } catch (e: unknown) {
      message.error(getErrorMessage(e, "删除失败"));
    }
  };

  const stopLocalLoginPolling = useCallback(() => {
    if (localLoginPollRef.current !== null) {
      window.clearInterval(localLoginPollRef.current);
      localLoginPollRef.current = null;
    }
  }, []);

  const pollLocalLoginStatus = useCallback(async () => {
    try {
      const res = await fetch("http://127.0.0.1:18765/status", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      const state = String(data?.state || "");
      const text = String(data?.message || "");
      if (state === "opening") {
        setLocalLoginHint("正在本机打开 Chrome 窗口，请稍候...");
      } else if (state === "waiting_login") {
        setLocalLoginHint(
          "本机 Chrome 已打开：请在弹出的懂车帝窗口完成登录。登录成功后会自动保存 Cookie，也可以点右下角“保存 Cookie 并关闭”或直接关闭窗口。"
        );
      } else if (state === "saving") {
        setLocalLoginHint("已检测到懂车帝登录态，正在保存 Cookie 到服务器...");
      } else if (state === "success") {
        stopLocalLoginPolling();
        setLocalLoginHint("");
        setLoginModalOpen(false);
        message.success(text || "Cookie 已保存到服务器");
        refreshAll();
        void fetchCookieHealth(true);
      } else if (state === "failed") {
        stopLocalLoginPolling();
        setLocalLoginHint(text || "本机登录失败，请重试");
        message.error(text || "本机登录失败");
      }
    } catch {
      // 本地助手未启动或刚关闭，不重复弹错；按钮点击时已经提示
    }
  }, [fetchCookieHealth, refreshAll, stopLocalLoginPolling]);

  const openLocalDongchediLogin = async () => {
    const token = getToken();
    if (!token) {
      message.error("请先登录 Carprice 网页");
      return;
    }
    setLocalLoginStarting(true);
    setLocalLoginHint("正在连接本机登录助手...");
    try {
      const res = await fetch("http://127.0.0.1:18765/start", {
        method: "POST",
        mode: "cors",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, server: window.location.origin }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      if (!data?.ok) {
        throw new Error(String(data?.error || "启动失败"));
      }
      setLocalLoginHint("已在本机打开懂车帝 Chrome 窗口，请登录后点“保存 Cookie 并关闭”或直接关闭窗口。");
      message.success("已在本机打开懂车帝登录窗口");
      stopLocalLoginPolling();
      localLoginPollRef.current = window.setInterval(() => {
        void pollLocalLoginStatus();
      }, 1500);
      void pollLocalLoginStatus();
    } catch {
      stopLocalLoginPolling();
      const hint =
        "本机登录助手未启动。请先在项目目录双击 scripts/启动本地懂车帝登录.command（或运行 .venv/bin/python scripts/local_dongchedi_login.py），然后回到这里再点一次。";
      setLocalLoginHint(hint);
      message.warning("本机登录助手未启动");
    } finally {
      setLocalLoginStarting(false);
    }
  };

  const openDongchediLogin = () => {
    setLoginStep(0);
    setLoginPhone("");
    setLoginCode("");
    setLoginSessionId("");
    setLoginPhoneMasked("");
    setLoginTip("");
    setLoginCaptcha(null);
    setLoginCaptchaDistance(0);
    setLocalLoginHint("");
    setLegacyLoginVisible(false);
    setLoginModalOpen(true);
  };

  const closeDongchediLogin = () => {
    const sessionId = loginSessionId;
    setLoginModalOpen(false);
    stopLocalLoginPolling();
    if (sessionId) {
      void api
        .post("/crawl-tasks/dongchedi-login/cancel", { session_id: sessionId })
        .catch(() => undefined);
      setLoginSessionId("");
    }
  };

  const sendDongchediCode = async () => {
    const phone = loginPhone.trim();
    if (!/^1[3-9]\d{9}$/.test(phone)) {
      message.warning("请输入正确的 11 位手机号");
      return;
    }
    setLoginSubmitting(true);
    setLoginTip("");
    try {
      const res = await api.post(
        "/crawl-tasks/dongchedi-login/start",
        { phone },
        { timeout: 70000 }
      );
      if (res.data?.session_id) {
        setLoginSessionId(res.data.session_id);
        setLoginPhoneMasked(res.data.phone_masked || "");
        if (res.data.status === "captcha_required" && res.data.captcha) {
          setLoginCaptcha(res.data.captcha);
          setLoginCaptchaDistance(0);
          setLoginStep(1);
          setLoginTip(res.data.message || "请完成拼图安全验证");
          message.info("懂车帝要求先完成拼图验证");
        } else {
          setLoginCaptcha(null);
          setLoginStep(2);
          setLoginTip(res.data.message || "验证码已发送，请查看手机短信");
          message.success("验证码已发送");
        }
      } else {
        const text = res.data?.message || "发送验证码失败";
        setLoginTip(text);
        message.error(text);
      }
    } catch (e: unknown) {
      const text = getErrorMessage(e, "发送验证码失败");
      setLoginTip(text);
      message.error(text);
    } finally {
      setLoginSubmitting(false);
    }
  };

  const handleCaptchaPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!loginCaptcha || loginSubmitting) return;
    const rect = event.currentTarget.getBoundingClientRect();
    captchaDragRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startDistance: loginCaptchaDistance,
      renderedWidth: rect.width || 1,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
    setCaptchaDragging(true);
  };

  const handleCaptchaPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = captchaDragRef.current;
    if (!drag || !loginCaptcha || drag.pointerId !== event.pointerId) return;
    const mainWidth = loginCaptcha.main_width || 340;
    const scale = mainWidth / drag.renderedWidth;
    const nextDistance =
      drag.startDistance + (event.clientX - drag.startX) * scale;
    const maxDrag = loginCaptcha.max_drag || 276;
    setLoginCaptchaDistance(Math.max(0, Math.min(maxDrag, nextDistance)));
  };

  const handleCaptchaPointerEnd = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = captchaDragRef.current;
    if (drag && drag.pointerId === event.pointerId) {
      try {
        event.currentTarget.releasePointerCapture(event.pointerId);
      } catch {
        // ignore
      }
    }
    captchaDragRef.current = null;
    setCaptchaDragging(false);
  };

  const submitDongchediCaptcha = async (action: "drag" | "refresh" = "drag") => {
    if (!loginSessionId) {
      setLoginStep(0);
      return;
    }
    if (action === "drag" && !loginCaptcha) {
      setLoginStep(0);
      return;
    }
    setLoginSubmitting(true);
    setLoginTip("");
    try {
      const res = await api.post(
        "/crawl-tasks/dongchedi-login/captcha",
        {
          session_id: loginSessionId,
          action,
          distance: action === "drag" ? loginCaptchaDistance : 0,
        },
        { timeout: 70000 }
      );
      if (res.data?.status === "code_sent") {
        setLoginCaptcha(null);
        setLoginStep(2);
        setLoginTip(res.data.message || "验证码已发送，请查看手机短信");
        message.success("验证通过，验证码已发送");
      } else if (res.data?.status === "captcha_required" && res.data.captcha) {
        setLoginCaptcha(res.data.captcha);
        setLoginCaptchaDistance(0);
        setLoginStep(1);
        const text = res.data.message || "还没有对齐，请再试一次";
        setLoginTip(text);
        message.warning(text);
      } else {
        const text = res.data?.message || "拼图验证失败，请重新发送验证码";
        setLoginTip(text);
        message.error(text);
      }
    } catch (e: unknown) {
      const text = getErrorMessage(e, "拼图验证失败");
      setLoginTip(text);
      message.error(text);
    } finally {
      setLoginSubmitting(false);
    }
  };

  const verifyDongchediCode = async () => {
    if (!loginSessionId) {
      setLoginStep(0);
      return;
    }
    const code = loginCode.trim();
    if (!/^\d{4,6}$/.test(code)) {
      message.warning("请输入 4-6 位数字验证码");
      return;
    }
    setLoginSubmitting(true);
    setLoginTip("");
    try {
      const res = await api.post(
        "/crawl-tasks/dongchedi-login/verify",
        { session_id: loginSessionId, code },
        { timeout: 70000 }
      );
      if (res.data?.status === "success") {
        setLoginSessionId("");
        setLoginModalOpen(false);
        message.success(res.data.message || "懂车帝登录成功，Cookie 已保存到服务器");
        refreshAll();
        void fetchCookieHealth(true);
      } else {
        const text = res.data?.message || "验证失败，请检查验证码";
        setLoginTip(text);
        message.error(text);
      }
    } catch (e: unknown) {
      const text = getErrorMessage(e, "验证失败");
      setLoginTip(text);
      message.error(text);
    } finally {
      setLoginSubmitting(false);
    }
  };

  const resetLoginPhone = () => {
    const sessionId = loginSessionId;
    if (sessionId) {
      void api
        .post("/crawl-tasks/dongchedi-login/cancel", { session_id: sessionId })
        .catch(() => undefined);
    }
    setLoginSessionId("");
    setLoginCode("");
    setLoginTip("");
    setLoginCaptcha(null);
    setLoginCaptchaDistance(0);
    setLoginStep(0);
  };

  const importCookieFile = async (file: File) => {
    setCookieImporting(true);
    try {
      const text = await file.text();
      const res = await api.post("/crawl-tasks/cookie-pool/import", { content: text });
      message.success(res.data?.message || "Cookie 导入成功");
      refreshAll();
      void fetchCookieHealth(true);
      setLoginModalOpen(false);
    } catch (e: unknown) {
      message.error(getErrorMessage(e, "导入 Cookie 失败"));
    } finally {
      setCookieImporting(false);
    }
  };

  // 统计数据
  const stats = {
    total: tasks.length,
    running: tasks.filter(t => t.status === "running").length,
    success: tasks.filter(t => t.status === "success").length,
    failed: tasks.filter(t => t.status === "failed").length,
  };

  const columns = [
    {
      title: "任务名称",
      dataIndex: "name",
      width: 200,
      render: (text: string) => (
        <Text style={{ color: "#e2e8f0", fontWeight: 500 }}>{text}</Text>
      ),
    },
    {
      title: "城市",
      dataIndex: "city_name",
      width: 100,
      render: (text: string) => (
        <Tag style={{ background: "rgba(34, 211, 238, 0.1)", color: "#22d3ee", border: "1px solid rgba(34, 211, 238, 0.3)" }}>
          {text}
        </Tag>
      ),
    },
    {
      title: "状态",
      dataIndex: "status",
      width: 120,
      render: (s: CrawlerTask["status"]) => {
        const config = statusConfig[s];
        return (
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span style={{ color: config.color }}>{config.icon}</span>
            <Text style={{ color: config.color }}>{config.text}</Text>
          </div>
        );
      },
    },
    {
      title: "创建时间",
      dataIndex: "created_at",
      width: 180,
      render: (text: string) => (
        <Text style={{ color: "#94a3b8" }}>{text}</Text>
      ),
    },
    {
      title: "更新时间",
      dataIndex: "updated_at",
      width: 180,
      render: (text: string) => (
        <Text style={{ color: "#94a3b8" }}>{text}</Text>
      ),
    },
    {
      title: "操作",
      width: 200,
      render: (_: unknown, task: CrawlerTask) => (
        <Space>
          <Button
            size="small"
            icon={<FileTextOutlined />}
            onClick={() => viewLogs(task)}
            style={{
              background: "rgba(34, 211, 238, 0.1)",
              border: "1px solid rgba(34, 211, 238, 0.3)",
              color: "#22d3ee",
            }}
          >
            日志
          </Button>
          <Button
            size="small"
            danger
            disabled={task.status !== "running"}
            onClick={() => cancelTask(task)}
            icon={<CloseCircleOutlined />}
          >
            取消
          </Button>
          <Button
            size="small"
            danger
            onClick={() => deleteTask(task)}
            icon={<DeleteOutlined />}
          >
            删除
          </Button>
        </Space>
      ),
    },
  ];

  const onStartTask = async (values: StartCrawlerFormValues) => {
    if (!values.write_local_db && !values.write_cloud_db) {
      message.warning("至少开启一个数据库写入开关");
      return;
    }
    const selectedNames: string[] = Array.isArray(values.city_names) ? values.city_names : [];
    if (!selectedNames.length) {
      message.warning("请至少选择一个城市");
      return;
    }
    const orderedCities = cityOptions.filter((c) => selectedNames.includes(c.label));

    let successCount = 0;
    const failedCities: string[] = [];
    try {
      for (const city of orderedCities) {
        if (city.value.startsWith("MISSING:")) {
          failedCities.push(`${city.label}(缺少编码)`);
          continue;
        }
        try {
          const startRes = await api.post("/crawl-tasks/start", {
            city_code: city.value,
            city_name: city.label,
            start_page: Number(values.start_page || 1),
            end_page: Number(values.end_page || 1),
            write_local_db: Boolean(values.write_local_db),
            write_cloud_db: Boolean(values.write_cloud_db),
            headless: Boolean(values.headless),
            use_cookie_pool: Boolean(values.use_cookie_pool),
            cookie_pool_dir: values.cookie_pool_dir?.trim() || null,
          });
          const taskId = startRes.data?.id as string | undefined;
          if (!taskId) {
            failedCities.push(`${city.label}(任务ID缺失)`);
            continue;
          }

          successCount += 1;
          setTasks((prev) => [startRes.data as CrawlerTask, ...prev.filter((t) => t.id !== taskId)]);
          refreshAll();
        } catch (e: unknown) {
          failedCities.push(`${city.label}(${getErrorMessage(e, "启动失败")})`);
        }
      }

      if (successCount > 0 && failedCities.length === 0) {
        message.success(`已提交 ${successCount} 个城市任务，将按队列逐个串行执行`);
      } else if (successCount > 0) {
        message.warning(`已提交 ${successCount} 个，失败 ${failedCities.length} 个：${failedCities.join("、")}`);
      } else {
        message.error("任务启动失败");
      }

      setStartModalOpen(false);
      form.resetFields();
      refreshAll();
    } catch (e: unknown) {
      message.error(getErrorMessage(e, "启动失败"));
    }
  };

  return (
    <div className="page-shell">
      {/* 页面标题 */}
      <div style={{ marginBottom: 24 }}>
        <Title level={2} style={{ color: "#f1f5f9", marginBottom: 8 }}>
          <BugOutlined style={{ marginRight: 12, color: "#22d3ee" }} />
          爬虫任务管理
        </Title>
        <Text style={{ color: "#94a3b8" }}>
          管理和监控车辆数据采集任务
        </Text>
      </div>

      {/* 统计卡片 */}
      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>总任务</Text>}
              value={stats.total}
              valueStyle={{ color: "#f1f5f9", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>运行中</Text>}
              value={stats.running}
              valueStyle={{ color: "#22d3ee", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>成功</Text>}
              value={stats.success}
              valueStyle={{ color: "#10b981", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>失败</Text>}
              value={stats.failed}
              valueStyle={{ color: "#ef4444", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }} loading={cookieStatsLoading}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>Cookie 总数</Text>}
              value={cookiePoolStats?.total_count || 0}
              valueStyle={{ color: "#f1f5f9", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }} loading={cookieStatsLoading}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>可用 Cookie</Text>}
              value={cookiePoolStats?.active_count || 0}
              valueStyle={{ color: "#10b981", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }} loading={cookieStatsLoading}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>已过期 Cookie</Text>}
              value={cookiePoolStats?.expired_count || 0}
              valueStyle={{ color: "#f59e0b", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card style={cardStyle} bodyStyle={{ padding: 20 }} loading={cookieStatsLoading}>
            <Statistic
              title={<Text style={{ color: "#94a3b8" }}>无效 Cookie 文件</Text>}
              value={cookiePoolStats?.invalid_count || 0}
              valueStyle={{ color: "#ef4444", fontSize: 28, fontWeight: 700 }}
            />
          </Card>
        </Col>
      </Row>
      {cookiePoolStats?.pool_dir && (
        <div
          style={{
            marginTop: -12,
            marginBottom: 16,
            display: "flex",
            alignItems: "center",
            gap: 12,
            flexWrap: "wrap",
          }}
        >
          <Text style={{ color: "#64748b", fontSize: 12 }}>
            Cookie 池目录：{cookiePoolStats.pool_dir}
          </Text>
          <Button
            size="small"
            icon={<ReloadOutlined />}
            loading={cookieStatsLoading}
            onClick={() => {
              void fetchCookieHealth(true);
            }}
            style={{
              background: "rgba(148, 163, 184, 0.1)",
              border: "1px solid rgba(148, 163, 184, 0.2)",
              color: "#94a3b8",
            }}
          >
            立即检测 Cookie
          </Button>
          {cookieHealth && (
            <Text style={{ color: "#64748b", fontSize: 12 }}>
              最近检测：{cookieHealth.checked_at}；后台每 {cookieHealth.check_interval_hours} 小时自动检测一次，下次约 {cookieHealth.next_check_at}
            </Text>
          )}
        </div>
      )}
      {cookieHealth?.cookies?.length ? (
        <div
          style={{
            marginBottom: 16,
            marginTop: -4,
            display: "flex",
            flexDirection: "column",
            gap: 4,
          }}
        >
          {cookieHealth.cookies.map((item) => {
            const statusText =
              item.status === "valid"
                ? item.expiring_soon
                  ? "即将过期"
                  : "有效"
                : item.status === "expired"
                  ? "已过期"
                  : item.status === "blocked"
                    ? "被安全验证拦截"
                    : item.status === "error"
                      ? "检测异常"
                      : "待确认";
            const color =
              item.status === "valid"
                ? item.expiring_soon
                  ? "#f59e0b"
                  : "#10b981"
                : item.status === "expired" ||
                    item.status === "invalid_format" ||
                    item.status === "error"
                  ? "#ef4444"
                  : "#f59e0b";
            return (
              <Text key={item.file} style={{ color, fontSize: 12 }}>
                {item.file}：{statusText} · {item.message} · 文件更新于 {item.updated_at}
                {item.expires_at
                  ? ` · Cookie 过期时间 ${item.expires_at}`
                  : " · 会话 Cookie（无固定过期时间）"}
                {typeof item.days_remaining === "number"
                  ? `（剩余 ${item.days_remaining} 天）`
                  : ""}
              </Text>
            );
          })}
        </div>
      ) : null}
      {cookieHealth?.status === "empty" && (
        <Alert
          type="warning"
          showIcon
          style={{
            marginBottom: 24,
            background: "rgba(245, 158, 11, 0.12)",
            border: "1px solid rgba(245, 158, 11, 0.35)",
          }}
          message={<Text style={{ color: "#fbbf24" }}>{cookieHealth.message}</Text>}
          description={
            <Text style={{ color: "#cbd5e1" }}>
              懂车帝二手车列表页需要登录后才能访问。点击右侧按钮，在本站输入手机号和验证码，服务器会自动打开懂车帝登录弹窗并保存 Cookie。
            </Text>
          }
          action={
            <Button
              type="primary"
              icon={<LoginOutlined />}
              onClick={openDongchediLogin}
              style={gradientButtonStyle}
            >
              登录懂车帝
            </Button>
          }
        />
      )}
      {cookieHealth &&
        (cookieHealth.status === "invalid" || cookieHealth.status === "expiring_soon") && (
          <Alert
            type={cookieHealth.status === "invalid" ? "error" : "warning"}
            showIcon
            style={{
              marginBottom: 24,
              background:
                cookieHealth.status === "invalid"
                  ? "rgba(239, 68, 68, 0.12)"
                  : "rgba(245, 158, 11, 0.12)",
              border:
                cookieHealth.status === "invalid"
                  ? "1px solid rgba(239, 68, 68, 0.35)"
                  : "1px solid rgba(245, 158, 11, 0.35)",
            }}
            message={
              <Text style={{ color: cookieHealth.status === "invalid" ? "#fca5a5" : "#fbbf24" }}>
                {cookieHealth.message}
              </Text>
            }
            description={
              <Text style={{ color: "#cbd5e1" }}>
                检测时间：{cookieHealth.checked_at}。失效 Cookie 会被自动移到 _expired 目录；请点击右侧重新登录，或导入新的 Cookie JSON 文件。
              </Text>
            }
            action={
              <Button
                type="primary"
                icon={<LoginOutlined />}
                onClick={openDongchediLogin}
                style={gradientButtonStyle}
              >
                重新登录
              </Button>
            }
          />
        )}
      {cookieHealth?.status === "healthy" && (
        <Alert
          type="success"
          showIcon
          style={{
            marginBottom: 24,
            background: "rgba(16, 185, 129, 0.1)",
            border: "1px solid rgba(16, 185, 129, 0.3)",
          }}
          message={<Text style={{ color: "#6ee7b7" }}>{cookieHealth.message}</Text>}
          description={
            <Text style={{ color: "#cbd5e1" }}>
              最近检测：{cookieHealth.checked_at}。网页打开期间每 60 秒自动检测一次，后台每 {cookieHealth.check_interval_hours} 小时巡检一次，启动爬虫前也会再校验一次。
            </Text>
          }
        />
      )}

      {/* 任务列表 */}
      <Card
        style={cardStyle}
        title={<Text style={{ color: "#f1f5f9", fontSize: 16, fontWeight: 600 }}>任务列表</Text>}
        extra={
          <Space>
            <Button
              icon={<LoginOutlined />}
              onClick={openDongchediLogin}
              style={{
                background: "rgba(34, 211, 238, 0.1)",
                border: "1px solid rgba(34, 211, 238, 0.3)",
                color: "#22d3ee",
              }}
            >
              登录懂车帝 / 导入 Cookie
            </Button>
            <Button
              icon={<ReloadOutlined />}
              onClick={refreshAll}
              style={{
                background: "rgba(148, 163, 184, 0.1)",
                border: "1px solid rgba(148, 163, 184, 0.2)",
                color: "#94a3b8",
              }}
            >
              刷新
            </Button>
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              onClick={() => setStartModalOpen(true)}
              style={gradientButtonStyle}
            >
              启动爬虫
            </Button>
          </Space>
        }
      >
        <Table
          rowKey="id"
          columns={columns}
          dataSource={tasks}
          loading={loading}
          pagination={{ pageSize: 10 }}
          style={{
            background: "transparent",
          }}
        />
      </Card>

      {/* 启动爬虫弹窗 */}
      <Modal
        title={<Text style={{ color: "#f1f5f9" }}>启动爬虫</Text>}
        open={startModalOpen}
        onCancel={() => setStartModalOpen(false)}
        footer={null}
        styles={{
          header: { background: "#0f172a", borderBottom: "1px solid rgba(148, 163, 184, 0.1)" },
          body: { background: "#0f172a" },
          mask: { background: "rgba(0, 0, 0, 0.7)" },
        }}
      >
        <Alert
          type="info"
          showIcon
          style={{
            marginBottom: 16,
            background: "rgba(34, 211, 238, 0.1)",
            border: "1px solid rgba(34, 211, 238, 0.3)",
          }}
          message={<Text style={{ color: "#7dd3fc" }}>任务会排队串行执行，已开启保守限速</Text>}
          description={
            <Text style={{ color: "#cbd5e1", fontSize: 13 }}>
              同一时间只会运行 1 个浏览器爬虫任务；列表页间隔约 5-8 秒、详情页约 3-5 秒、参数页约 2-3.5 秒，避免请求过密导致 Cookie 很快失效。
            </Text>
          }
        />
        <Form
          form={form}
          onFinish={onStartTask}
          layout="vertical"
          initialValues={{
            start_page: 1,
            end_page: 1,
            write_local_db: true,
            write_cloud_db: false,
            headless: true,
            use_cookie_pool: true,
            cookie_pool_dir: "",
            city_names: [],
          }}
        >
          <Form.Item
            label={<Text style={{ color: "#94a3b8" }}>城市（支持多选）</Text>}
            required
          >
            <Space direction="vertical" style={{ width: "100%" }} size={8}>
              <Input
                value={cityKeyword}
                onChange={(e) => setCityKeyword(e.target.value)}
                placeholder="搜索城市（例如：北京 / 阿拉善 / 黔南）"
                allowClear
                style={{ background: "rgba(15, 23, 42, 0.6)" }}
              />
              <Checkbox
                indeterminate={hasAnySelected && !allSelected}
                checked={allSelected}
                onChange={(e) => {
                  form.setFieldValue(
                    "city_names",
                    e.target.checked ? cityOptions.map((item) => item.label) : []
                  );
                }}
                style={{ color: "#dbeafe" }}
              >
                全选
              </Checkbox>
              <Form.Item
                noStyle
                name="city_names"
                rules={[{ required: true, type: "array", min: 1, message: "请选择至少一个城市" }]}
              >
                <Checkbox.Group
                  style={{ width: "100%" }}
                  onChange={(vals) => {
                    form.setFieldValue("city_names", Array.from(new Set(vals as string[])));
                  }}
                >
                  <div
                    style={{
                      maxHeight: 220,
                      overflowY: "auto",
                      border: "1px solid rgba(148, 163, 184, 0.2)",
                      borderRadius: 8,
                      padding: 10,
                      background: "rgba(15, 23, 42, 0.45)",
                    }}
                  >
                    {CITY_GROUPS.map((group) => {
                      const optionsInGroup = group.cities
                        .map((name) =>
                          cityOptions.find((opt) => opt.label === name)
                        )
                        .filter((opt): opt is CityOption => Boolean(opt))
                        .filter((opt) =>
                          cityKeyword.trim()
                            ? opt.label.includes(cityKeyword.trim())
                            : true
                        );

                      if (!optionsInGroup.length) return null;
                      return (
                        <div key={group.key} style={{ marginBottom: 10 }}>
                          <Text style={{ color: "#7dd3fc", fontWeight: 600 }}>{group.title}</Text>
                          <Row gutter={[8, 8]} style={{ marginTop: 6 }}>
                            {optionsInGroup.map((city) => (
                              <Col xs={12} sm={8} md={6} key={`${group.key}-${city.label}`}>
                                <Checkbox value={city.label} style={{ color: "#cbd5e1" }}>
                                  {city.label}
                                </Checkbox>
                              </Col>
                            ))}
                          </Row>
                        </div>
                      );
                    })}
                  </div>
                </Checkbox.Group>
              </Form.Item>
            </Space>
          </Form.Item>

          <Form.Item name="start_page" label={<Text style={{ color: "#94a3b8" }}>开始页</Text>}>
            <Input placeholder="1" style={{ background: "rgba(15, 23, 42, 0.6)" }} />
          </Form.Item>

          <Form.Item name="end_page" label={<Text style={{ color: "#94a3b8" }}>结束页</Text>}>
            <Input placeholder="1" style={{ background: "rgba(15, 23, 42, 0.6)" }} />
          </Form.Item>

          <Form.Item
            name="write_local_db"
            label={<Text style={{ color: "#94a3b8" }}>写入本地数据库</Text>}
            valuePropName="checked"
          >
            <Switch checkedChildren="开" unCheckedChildren="关" />
          </Form.Item>

          <Form.Item
            name="write_cloud_db"
            label={<Text style={{ color: "#94a3b8" }}>写入云端数据库</Text>}
            valuePropName="checked"
          >
            <Switch checkedChildren="开" unCheckedChildren="关" />
          </Form.Item>

          <Form.Item
            name="headless"
            label={<Text style={{ color: "#94a3b8" }}>无头模式</Text>}
            valuePropName="checked"
          >
            <Switch checkedChildren="无头" unCheckedChildren="有头" />
          </Form.Item>

          <Form.Item
            name="use_cookie_pool"
            label={<Text style={{ color: "#94a3b8" }}>启用 Cookie 池</Text>}
            valuePropName="checked"
            tooltip="从后端 cookie 池目录随机选择一个可用 JSON 状态文件。"
          >
            <Switch checkedChildren="开" unCheckedChildren="关" />
          </Form.Item>

          <Form.Item noStyle shouldUpdate={(prev, cur) => prev.use_cookie_pool !== cur.use_cookie_pool}>
            {({ getFieldValue }) =>
              getFieldValue("use_cookie_pool") ? (
                <Form.Item
                  name="cookie_pool_dir"
                  label={<Text style={{ color: "#94a3b8" }}>Cookie 池目录（可选）</Text>}
                  tooltip="留空则使用后端默认目录 data/crawl/cookie_pool"
                >
                  <Input
                    placeholder="例如: data/crawl/cookie_pool"
                    style={{ background: "rgba(15, 23, 42, 0.6)" }}
                  />
                </Form.Item>
              ) : null
            }
          </Form.Item>

          <Form.Item>
            <Button type="primary" htmlType="submit" block style={gradientButtonStyle}>
              开始爬虫
            </Button>
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={
          <Text style={{ color: "#f1f5f9" }}>
            <LoginOutlined style={{ marginRight: 8, color: "#22d3ee" }} />
            懂车帝登录 / 导入 Cookie
          </Text>
        }
        open={loginModalOpen}
        onCancel={closeDongchediLogin}
        footer={null}
        width={520}
        maskClosable={false}
        styles={{
          header: { background: "#0f172a", borderBottom: "1px solid rgba(148, 163, 184, 0.1)" },
          body: { background: "#0f172a" },
          mask: { background: "rgba(0, 0, 0, 0.7)" },
        }}
      >
        <Alert
          type="success"
          showIcon
          style={{
            marginBottom: 14,
            background: "rgba(16, 185, 129, 0.1)",
            border: "1px solid rgba(16, 185, 129, 0.35)",
          }}
          message={<Text style={{ color: "#6ee7b7", fontWeight: 600 }}>推荐：在本机真实 Chrome 里登录懂车帝</Text>}
          description={
            <Text style={{ color: "#cbd5e1", fontSize: 13 }}>
              点击下面按钮后，会在你这台 Mac 上弹出真实懂车帝网页。你直接用本地浏览器完成手机号、验证码登录，登录成功后会自动保存 Cookie；也可以点页面右下角的“保存 Cookie 并关闭”，或者直接点红叉关闭窗口保存。
            </Text>
          }
        />
        <Button
          type="primary"
          size="large"
          block
          icon={<LoginOutlined />}
          loading={localLoginStarting}
          onClick={() => {
            void openLocalDongchediLogin();
          }}
          style={{ ...gradientButtonStyle, marginBottom: 10 }}
        >
          在本机打开懂车帝登录
        </Button>
        {localLoginHint && (
          <Alert
            type="info"
            showIcon
            message={<Text style={{ color: "#cbd5e1" }}>{localLoginHint}</Text>}
            style={{
              marginBottom: 10,
              background: "rgba(15, 23, 42, 0.6)",
              border: "1px solid rgba(148, 163, 184, 0.2)",
            }}
          />
        )}
        <Button
          type="link"
          block
          onClick={() => setLegacyLoginVisible((v) => !v)}
          style={{ color: "#64748b", marginBottom: 8 }}
        >
          {legacyLoginVisible ? "收起服务器远程登录（备用）" : "仍使用服务器远程登录（备用）"}
        </Button>
        {legacyLoginVisible && (
          <>
        <Steps
          size="small"
          current={loginStep}
          style={{ margin: "18px 0" }}
          items={[{ title: "输入手机号" }, { title: "完成拼图验证" }, { title: "输入验证码" }]}
        />
        {loginStep === 0 ? (
          <Form
            layout="vertical"
            onFinish={() => {
              void sendDongchediCode();
            }}
          >
            <Form.Item label={<Text style={{ color: "#94a3b8" }}>手机号</Text>} required>
              <Input
                size="large"
                value={loginPhone}
                onChange={(e) =>
                  setLoginPhone(e.target.value.replace(/\D/g, "").slice(0, 11))
                }
                placeholder="请输入 11 位手机号"
                maxLength={11}
                inputMode="numeric"
                autoComplete="tel"
                style={{ background: "rgba(15, 23, 42, 0.6)" }}
              />
            </Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              block
              loading={loginSubmitting}
              style={gradientButtonStyle}
            >
              发送验证码
            </Button>
          </Form>
        ) : loginStep === 1 ? (
          <div>
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              message={<Text style={{ color: "#fde68a" }}>懂车帝弹出了拼图安全验证</Text>}
              description={
                <Text style={{ color: "#cbd5e1", fontSize: 13 }}>
                  用鼠标或手指直接拖动下方图片里的拼图块，让拼图块和背景对应位置对齐；也可以拖动滑块微调。对齐后点击“提交拼图验证”，服务器会按你给出的位置同步拖动真实滑块。
                </Text>
              }
            />
            {loginCaptcha ? (
              <div style={{ textAlign: "center", marginBottom: 12 }}>
                {loginCaptcha.background && loginCaptcha.piece ? (
                  <div
                    onPointerDown={handleCaptchaPointerDown}
                    onPointerMove={handleCaptchaPointerMove}
                    onPointerUp={handleCaptchaPointerEnd}
                    onPointerCancel={handleCaptchaPointerEnd}
                    style={{
                      position: "relative",
                      width: "100%",
                      maxWidth: loginCaptcha.main_width || 340,
                      aspectRatio: `${loginCaptcha.main_width || 340} / ${
                        loginCaptcha.main_height || 212
                      }`,
                      margin: "0 auto",
                      borderRadius: 8,
                      overflow: "hidden",
                      border: "1px solid rgba(148, 163, 184, 0.25)",
                      cursor: loginSubmitting ? "not-allowed" : captchaDragging ? "grabbing" : "grab",
                      touchAction: "none",
                      userSelect: "none",
                      background: "#0f172a",
                    }}
                  >
                    <img
                      src={loginCaptcha.background}
                      alt="懂车帝拼图背景"
                      draggable={false}
                      style={{
                        display: "block",
                        width: "100%",
                        height: "100%",
                        pointerEvents: "none",
                        userSelect: "none",
                      }}
                    />
                    <img
                      src={loginCaptcha.piece}
                      alt="拖动拼图块"
                      draggable={false}
                      style={{
                        position: "absolute",
                        left: `${
                          (((loginCaptcha.piece_left || 0) + loginCaptchaDistance) /
                            (loginCaptcha.main_width || 340)) *
                          100
                        }%`,
                        top: `${
                          ((loginCaptcha.piece_top || 0) /
                            (loginCaptcha.main_height || 212)) *
                          100
                        }%`,
                        width: `${
                          ((loginCaptcha.piece_width || 67.75) /
                            (loginCaptcha.main_width || 340)) *
                          100
                        }%`,
                        height: `${
                          ((loginCaptcha.piece_height || 67.75) /
                            (loginCaptcha.main_height || 212)) *
                          100
                        }%`,
                        pointerEvents: "none",
                        userSelect: "none",
                        filter: captchaDragging
                          ? "drop-shadow(0 0 6px rgba(34, 211, 238, 0.95))"
                          : "drop-shadow(0 1px 3px rgba(0, 0, 0, 0.45))",
                      }}
                    />
                  </div>
                ) : (
                  <img
                    src={loginCaptcha.image}
                    alt="懂车帝拼图验证"
                    style={{
                      width: "100%",
                      maxWidth: loginCaptcha.width || 380,
                      borderRadius: 8,
                      border: "1px solid rgba(148, 163, 184, 0.25)",
                      userSelect: "none",
                    }}
                    draggable={false}
                  />
                )}
                <div style={{ padding: "10px 6px 0" }}>
                  <Slider
                    min={0}
                    max={Math.max(1, Math.round(loginCaptcha.max_drag || 276))}
                    value={loginCaptchaDistance}
                    onChange={(value) => setLoginCaptchaDistance(Number(value))}
                    disabled={loginSubmitting}
                    tooltip={{ formatter: null }}
                  />
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      color: "#64748b",
                      fontSize: 12,
                      marginTop: -4,
                    }}
                  >
                    <span>← 起始位置</span>
                    <span>
                      已拖动 {Math.round(loginCaptchaDistance)} /{" "}
                      {Math.round(loginCaptcha.max_drag || 276)} 像素
                    </span>
                    <span>最右 →</span>
                  </div>
                </div>
              </div>
            ) : (
              <Alert
                type="info"
                showIcon
                message={<Text style={{ color: "#cbd5e1" }}>验证码截图加载失败，请换一张或重新发送</Text>}
                style={{ marginBottom: 12 }}
              />
            )}
            {loginTip && (
              <Alert
                type="info"
                showIcon
                message={<Text style={{ color: "#cbd5e1" }}>{loginTip}</Text>}
                style={{
                  marginBottom: 12,
                  background: "rgba(15, 23, 42, 0.6)",
                  border: "1px solid rgba(148, 163, 184, 0.2)",
                }}
              />
            )}
            <Button
              type="primary"
              block
              loading={loginSubmitting}
              disabled={!loginCaptcha}
              onClick={() => {
                void submitDongchediCaptcha("drag");
              }}
              style={gradientButtonStyle}
            >
              提交拼图验证并发送验证码
            </Button>
            <Space style={{ width: "100%", justifyContent: "center", marginTop: 8 }}>
              <Button
                type="link"
                loading={loginSubmitting}
                disabled={!loginCaptcha}
                onClick={() => {
                  void submitDongchediCaptcha("refresh");
                }}
                style={{ color: "#94a3b8" }}
              >
                换一张
              </Button>
              <Button
                type="link"
                disabled={loginSubmitting}
                onClick={resetLoginPhone}
                style={{ color: "#94a3b8" }}
              >
                换个手机号重新发送
              </Button>
            </Space>
          </div>
        ) : (
          <Form
            layout="vertical"
            onFinish={() => {
              void verifyDongchediCode();
            }}
          >
            <div style={{ marginBottom: 14 }}>
              <Text style={{ color: "#94a3b8" }}>验证码已发送至：</Text>
              <Text style={{ color: "#e2e8f0", fontWeight: 600 }}>
                {loginPhoneMasked || "你的手机号"}
              </Text>
            </div>
            <Form.Item label={<Text style={{ color: "#94a3b8" }}>短信验证码</Text>} required>
              <Input
                size="large"
                value={loginCode}
                onChange={(e) =>
                  setLoginCode(e.target.value.replace(/\D/g, "").slice(0, 6))
                }
                placeholder="请输入短信验证码"
                maxLength={6}
                inputMode="numeric"
                autoComplete="one-time-code"
                style={{ background: "rgba(15, 23, 42, 0.6)" }}
              />
            </Form.Item>
            {loginTip && (
              <Alert
                type="info"
                showIcon
                message={<Text style={{ color: "#cbd5e1" }}>{loginTip}</Text>}
                style={{
                  marginBottom: 14,
                  background: "rgba(15, 23, 42, 0.6)",
                  border: "1px solid rgba(148, 163, 184, 0.2)",
                }}
              />
            )}
            <Button
              type="primary"
              htmlType="submit"
              block
              loading={loginSubmitting}
              style={gradientButtonStyle}
            >
              验证并保存 Cookie
            </Button>
            <Button
              type="link"
              block
              onClick={resetLoginPhone}
              disabled={loginSubmitting}
              style={{ color: "#94a3b8", marginTop: 6 }}
            >
              换个手机号重新发送
            </Button>
          </Form>
        )}
          </>
        )}
        <Divider style={{ borderColor: "rgba(148, 163, 184, 0.15)", color: "#64748b" }}>
          或者
        </Divider>
        <Upload
          accept=".json"
          showUploadList={false}
          beforeUpload={(file) => {
            void importCookieFile(file);
            return false;
          }}
        >
          <Button
            block
            loading={cookieImporting}
            icon={<UploadOutlined />}
            style={{
              background: "rgba(148, 163, 184, 0.1)",
              border: "1px solid rgba(148, 163, 184, 0.2)",
              color: "#cbd5e1",
            }}
          >
            导入 Cookie JSON 文件（备用）
          </Button>
        </Upload>
        <Text style={{ display: "block", marginTop: 8, color: "#64748b", fontSize: 12 }}>
          支持 Playwright storage_state 格式，文件里需要包含 dongchedi.com 域名的 Cookie；导入后同样保存到服务器 Cookie 池。
        </Text>
      </Modal>

      <Modal
        title={<Text style={{ color: "#f1f5f9" }}>{logTitle}</Text>}
        open={logModalOpen}
        onCancel={() => setLogModalOpen(false)}
        footer={null}
        width={700}
        styles={{
          header: { background: "#0f172a", borderBottom: "1px solid rgba(148, 163, 184, 0.1)" },
          body: { background: "#0f172a" },
          mask: { background: "rgba(0, 0, 0, 0.7)" },
        }}
      >
        <pre
          style={{
            whiteSpace: "pre-wrap",
            maxHeight: 500,
            overflow: "auto",
            background: "rgba(15, 23, 42, 0.8)",
            padding: 16,
            borderRadius: 8,
            color: "#e2e8f0",
            border: "1px solid rgba(148, 163, 184, 0.1)",
          }}
        >
          {logText || "暂无日志"}
        </pre>
      </Modal>
    </div>
  );
}
