import React, { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import {
  Form,
  Input,
  Button,
  Typography,
  Card,
  message,
} from "antd";
import { api, getErrorMessage } from "../api/client";
import { setToken } from "../auth/token";
import { AFTER_LOGIN_REDIRECT } from "../config/routes";

const { Title, Text } = Typography;

interface LoginFormValues {
  email: string;
  password?: string;
  code?: string;
}

const DEMO_PASSWORD = "Aa451145473";
const DEMO_ACCOUNTS = [
  { label: "管理员", email: "admin@nrydawang.shop", hint: "后台监控 / 用户管理" },
  { label: "买家", email: "buyer@nrydawang.shop", hint: "看车 / 购车意向 / AI 知识库" },
  { label: "卖家", email: "seller@nrydawang.shop", hint: "车源 / 私信" },
];

const LoginPage: React.FC = () => {
  const [form] = Form.useForm<LoginFormValues>();

  const [mode, setMode] = useState<"password" | "code">("password");
  const [loading, setLoading] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [countdown, setCountdown] = useState(0);

  const navigate = useNavigate();

  // ======================
  // 发送邮箱验证码
  // ======================
  const sendEmailCode = async () => {
    try {
      const email = form.getFieldValue("email");
      if (!email) {
        message.warning("请先输入邮箱");
        return;
      }

      setSendingCode(true);
      const res = await api.post("/auth/email/code", { email });
      const debugCode = res.data?.debug_code;
      if (debugCode) {
        form.setFieldValue("code", debugCode);
        message.success(`开发模式验证码已自动填入：${debugCode}`);
      } else {
        message.success(res.data?.message || "验证码已发送，请查收邮箱");
      }

      // 60s 倒计时
      setCountdown(60);
      const timer = setInterval(() => {
        setCountdown((c) => {
          if (c <= 1) {
            clearInterval(timer);
            return 0;
          }
          return c - 1;
        });
      }, 1000);
    } catch (err: unknown) {
      message.error(getErrorMessage(err, "发送验证码失败"));
    } finally {
      setSendingCode(false);
    }
  };

  // ======================
  // 演示账号一键登录
  // ======================
  const quickLogin = async (account: (typeof DEMO_ACCOUNTS)[number]) => {
    try {
      setLoading(true);
      setMode("password");
      form.setFieldsValue({ email: account.email, password: DEMO_PASSWORD });

      const formData = new URLSearchParams();
      formData.append("username", account.email);
      formData.append("password", DEMO_PASSWORD);
      const res = await api.post("/auth/login", formData, {
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
      });
      const { access_token } = res.data;
      setToken(access_token);
      message.success(`已以${account.label}身份登录`);
      navigate(AFTER_LOGIN_REDIRECT, { replace: true });
    } catch (err: unknown) {
      message.error(getErrorMessage(err, "演示账号登录失败"));
    } finally {
      setLoading(false);
    }
  };

  // ======================
  // 提交登录
  // ======================
  const onFinish = async (values: LoginFormValues) => {
    try {
      setLoading(true);

      let res;

      if (mode === "password") {
        // -------- 密码登录 --------
        const formData = new URLSearchParams();
        formData.append("username", values.email);
        formData.append("password", values.password!);

        res = await api.post("/auth/login", formData, {
          headers: {
            "Content-Type": "application/x-www-form-urlencoded",
          },
        });
      } else {
        // -------- 邮箱验证码登录 --------
        res = await api.post("/auth/email/code-login", {
          email: values.email,
          code: values.code,
        });
      }

      const { access_token } = res.data;
      setToken(access_token);
      message.success("登录成功");
      navigate(AFTER_LOGIN_REDIRECT, { replace: true });
    } catch (err: unknown) {
      message.error(getErrorMessage(err, "登录失败"));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background:
          "radial-gradient(800px 400px at 85% -10%, rgba(34,211,238,0.25), transparent 60%), radial-gradient(700px 500px at 10% -20%, rgba(249,115,22,0.2), transparent 60%), #0b0f14",
      }}
    >
      <Card style={{ width: 420, borderRadius: 18 }}>
        <Title level={3} style={{ textAlign: "center", marginBottom: 8 }}>
          车辆智能平台 · 登录
        </Title>
        <Text type="secondary" style={{ display: "block", textAlign: "center", marginBottom: 16 }}>
          面试演示账号（密码均为 {DEMO_PASSWORD}）
        </Text>

        <div
          style={{
            marginBottom: 18,
            padding: "10px 12px",
            borderRadius: 10,
            background: "#f0f7ff",
            border: "1px solid #d7e9ff",
          }}
        >
          <div style={{ fontSize: 12, color: "#4b6b95", marginBottom: 8, lineHeight: 1.6 }}>
            默认已填入管理员账号，可直接点击“登录”；也可以一键切换角色体验：
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {DEMO_ACCOUNTS.map((account) => (
              <Button
                key={account.email}
                size="small"
                disabled={loading}
                title={account.hint}
                onClick={() => quickLogin(account)}
              >
                {account.label}一键体验
              </Button>
            ))}
          </div>
        </div>

        <Form
          form={form}
          layout="vertical"
          onFinish={onFinish}
          autoComplete="off"
          initialValues={{ email: "admin@nrydawang.shop", password: DEMO_PASSWORD }}
        >
          {/* 邮箱 */}
          <Form.Item
            label="邮箱"
            name="email"
            rules={[
              { required: true, message: "请输入邮箱" },
              { type: "email", message: "邮箱格式不正确" },
            ]}
          >
            <Input placeholder="请输入邮箱" />
          </Form.Item>

          {/* 密码登录 */}
          {mode === "password" && (
            <Form.Item
              label="密码"
              name="password"
              rules={[{ required: true, message: "请输入密码" }]}
            >
              <Input.Password placeholder="请输入密码" />
            </Form.Item>
          )}

          {/* 验证码登录 */}
          {mode === "code" && (
            <Form.Item label="邮箱验证码" required>
              <Input.Group compact>
                <Form.Item
                  name="code"
                  noStyle
                  rules={[{ required: true, message: "请输入验证码" }]}
                >
                  <Input
                    style={{ width: "60%" }}
                    placeholder="6 位验证码"
                  />
                </Form.Item>
                <Button
                  style={{ width: "40%" }}
                  loading={sendingCode}
                  disabled={countdown > 0}
                  onClick={sendEmailCode}
                >
                  {countdown > 0 ? `${countdown}s` : "获取验证码"}
                </Button>
              </Input.Group>
            </Form.Item>
          )}

          {/* 登录按钮 */}
          <Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              block
              loading={loading}
              style={{ marginTop: 8 }}
            >
              登录
            </Button>
          </Form.Item>
        </Form>

        {/* 切换登录方式 */}
        <div style={{ textAlign: "center", marginTop: 8 }}>
          <Button
            type="link"
            onClick={() =>
              setMode(mode === "password" ? "code" : "password")
            }
          >
            {mode === "password"
              ? "使用邮箱验证码登录"
              : "使用密码登录"}
          </Button>
        </div>

        {/* 注册入口 */}
        <div style={{ textAlign: "center", marginTop: 4 }}>
          <Text type="secondary">
            还没有账号？<Link to="/register">去注册</Link>
          </Text>
        </div>
      </Card>
    </div>
  );
};

export default LoginPage;
