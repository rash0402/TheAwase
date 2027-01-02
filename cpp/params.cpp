#include "theawase/params.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <map>
#include <memory>
#include <set>
#include <stdexcept>
#include <type_traits>
#include <utility>

namespace theawase {
namespace {

struct Json {
    enum Kind { Null, Bool, Number, String, Array, Object } kind = Null;
    bool boolean = false;
    double number = 0.0;
    std::string string;  // 文字列、または数値の元の書き方
    std::vector<Json> items;
    std::vector<std::pair<std::string, Json>> fields;
    const Json* get(const std::string& k) const {
        for (const auto& f : fields)
            if (f.first == k) return &f.second;
        return nullptr;
    }
};

class Parser {
  public:
    explicit Parser(const std::string& s) : s_(s) {}
    Json parse() {
        Json v = value(0);
        skip();
        if (i_ != s_.size()) fail("余分な文字があります");
        return v;
    }

  private:
    [[noreturn]] void fail(const std::string& m) const { throw std::runtime_error("JSON の " + std::to_string(i_) + " 文字目: " + m); }
    void skip() {
        while (i_ < s_.size() && (s_[i_] == ' ' || s_[i_] == '\n' || s_[i_] == '\r' || s_[i_] == '\t')) ++i_;
    }
    char peek() {
        skip();
        if (i_ >= s_.size()) fail("途中で終わっています");
        return s_[i_];
    }
    void expect(char c) {
        if (peek() != c) fail(std::string("'") + c + "' が必要です");
        ++i_;
    }
    bool word(const char* w) {
        std::string t(w);
        if (s_.compare(i_, t.size(), t) != 0) return false;
        i_ += t.size();
        return true;
    }
    Json value(int depth) {
        if (depth > 32) fail("入れ子が深すぎます");
        Json v;
        char c = peek();
        if (c == '{') {
            v.kind = Json::Object;
            ++i_;
            if (peek() == '}') { ++i_; return v; }
            for (;;) {
                if (peek() != '"') fail("項目名が必要です");
                std::string k = text();
                if (v.get(k)) fail("項目 " + k + " が 2 回あります");
                expect(':');
                v.fields.emplace_back(k, value(depth + 1));
                if (peek() == ',') { ++i_; continue; }
                expect('}');
                return v;
            }
        }
        if (c == '[') {
            v.kind = Json::Array;
            ++i_;
            if (peek() == ']') { ++i_; return v; }
            for (;;) {
                v.items.push_back(value(depth + 1));
                if (peek() == ',') { ++i_; continue; }
                expect(']');
                return v;
            }
        }
        if (c == '"') {
            v.kind = Json::String;
            v.string = text();
            return v;
        }
        if (word("null")) return v;
        if (word("true")) { v.kind = Json::Bool; v.boolean = true; return v; }
        if (word("false")) { v.kind = Json::Bool; return v; }
        size_t j = i_;
        while (j < s_.size() && std::string("+-.eE0123456789").find(s_[j]) != std::string::npos) ++j;
        v.string = s_.substr(i_, j - i_);
        char* end = nullptr;
        v.number = std::strtod(v.string.c_str(), &end);
        if (v.string.empty() || *end != 0) fail("値が読めません");
        v.kind = Json::Number;
        i_ = j;
        return v;
    }
    std::string text() {
        std::string out;
        ++i_;
        while (i_ < s_.size() && s_[i_] != '"') {
            char c = s_[i_++];
            if (c != '\\') { out += c; continue; }
            if (i_ >= s_.size()) break;
            c = s_[i_++];
            if (c == 'n') out += '\n';
            else if (c == 't') out += '\t';
            else if (c == 'u') { i_ = std::min(i_ + 4, s_.size()); out += '?'; }  // 注記の中だけに現れる
            else out += c;
        }
        if (i_ >= s_.size()) fail("文字列が閉じていません");
        ++i_;
        return out;
    }
    const std::string& s_;
    size_t i_ = 0;
};

[[noreturn]] void bad(const std::string& path, const std::string& m) { throw std::runtime_error(path + ": " + m); }

std::string norm_unit(const std::string& u) {
    std::string out;
    for (size_t i = 0; i < u.size(); ++i) {
        if (u.compare(i, 2, "\xC2\xB7") == 0) { ++i; continue; }    // ·
        if (u.compare(i, 3, "\xE2\x8B\x85") == 0) { i += 2; continue; }  // ⋅
        if (u[i] != ' ' && u[i] != '*') out += u[i];
    }
    return out;
}

void convert(double& out, const Json& v, const std::string& path) {
    if (v.kind != Json::Number) bad(path, "数値が必要です");
    if (!std::isfinite(v.number)) bad(path, "有限の数値が必要です");
    out = v.number;
}
void convert(int64_t& out, const Json& v, const std::string& path) {
    if (v.kind != Json::Number || v.string.find_first_of(".eE") != std::string::npos) bad(path, "整数が必要です");
    out = int64_t(v.number);
}
void convert(bool& out, const Json& v, const std::string& path) {
    if (v.kind != Json::Bool) bad(path, "真偽値が必要です");
    out = v.boolean;
}
void convert(std::string& out, const Json& v, const std::string& path) {
    if (v.kind != Json::String) bad(path, "文字列が必要です");
    out = v.string;
}
template <class T> void convert(std::optional<T>& out, const Json& v, const std::string& path) {
    if (v.kind == Json::Null) { out.reset(); return; }
    T t{};
    convert(t, v, path);
    out = t;
}
template <size_t N> void convert(std::array<double, N>& out, const Json& v, const std::string& path) {
    if (v.kind != Json::Array || v.items.size() != N) bad(path, "要素数 " + std::to_string(N) + " のリストが必要です");
    for (size_t i = 0; i < N; ++i) convert(out[i], v.items[i], path + "[" + std::to_string(i) + "]");
}
template <class T> void build(T& p, const Json& data, const std::string& path);
void convert(std::vector<FloatSegment>& out, const Json& v, const std::string& path) {
    if (v.kind != Json::Array) bad(path, "リストが必要です");
    out.clear();
    for (size_t i = 0; i < v.items.size(); ++i) {
        FloatSegment s;
        build(s, v.items[i], path + "[" + std::to_string(i) + "]");
        out.push_back(s);
    }
}

template <class T> bool not_positive(const T&) { return false; }
bool not_positive(double v) { return v <= 0.0; }
bool not_positive(int64_t v) { return v <= 0; }
bool not_positive(const std::optional<double>& v) { return v && *v <= 0.0; }

void check_known(const Json& data, const std::set<std::string>& names, const std::string& path) {
    for (const auto& f : data.fields)
        if (f.first.rfind("_", 0) != 0 && !names.count(f.first)) bad(path, "未知のキー " + f.first);
}

template <class T> void build(T& p, const Json& data, const std::string& path) {
    if (data.kind == Json::Null) return;
    if (data.kind != Json::Object) bad(path, "マッピングが必要です");
    std::set<std::string> names;
    visit(p, [&](const char* name, auto& field, const char* unit) {
        names.insert(name);
        const Json* raw = data.get(name);
        if (!raw) return;
        std::string sub = path + "." + name;
        if (raw->kind == Json::Object && raw->get("value")) {
            if (const Json* u = raw->get("unit"))
                if (norm_unit(u->string) != norm_unit(unit)) bad(sub, "単位が違います（ファイル: " + u->string + ", 期待: " + unit + "）");
            raw = raw->get("value");
        }
        convert(field, *raw, sub);
        const auto& pos = positive_params();
        if (not_positive(field) && std::find(pos.begin(), pos.end(), sub) != pos.end()) bad(sub, "0 より大きい値が必要です");
    });
    check_known(data, names, path);
}

template <class T> void build_game(T& p, const Json* data, const std::string& path) {
    if (!data) return;
    build(p, *data, path);
    visit(p, [&](const char* name, auto& field, const char*) {
        auto has = [name](const std::vector<std::string>& v) { return std::find(v.begin(), v.end(), name) != v.end(); };
        if constexpr (std::is_same_v<std::decay_t<decltype(field)>, double>) {
            if (has(game_positive()) && field <= 0.0) bad(path + "." + name, "0 より大きい値が必要です");
            if (has(game_non_negative()) && field < 0.0) bad(path + "." + name, "0 以上の値が必要です");
        }
    });
}

}  // namespace

GameConfig load_game_json(const std::string& text, const GameConfig& base) {
    Json root = Parser(text).parse();
    if (root.kind != Json::Object) throw std::runtime_error("操作の設定ファイルの最上位はマッピングである必要があります");
    GameConfig c = base;
    build_game(c.input, root.get("input"), "input");
    build_game(c.session, root.get("session"), "session");
    check_known(root, {"input", "session"}, "<root>");
    if (c.session.intake_time_min >= c.session.intake_time_max) bad("session.intake_time_min", "intake_time_max より小さい値が必要です");
    if (c.session.hold_time_min >= c.session.hold_time_max) bad("session.hold_time_min", "hold_time_max より小さい値が必要です");
    return c;
}

CoreParams for_length(const CoreParams& base, double length) {
    CoreParams p = base;
    if (length == base.fish.length) return p;
    const double k = length / base.fish.length, k2 = k * k, k3 = k * k * k;
    FishParams& f = p.fish;
    f.length = length;
    f.mass *= k3;
    f.frontal_area *= k2;
    f.thrust_max *= k2;
    f.yaw_inertia = f.yaw_inertia * k2 * k3;
    f.yaw_damping = f.yaw_damping * k2 * k3;
    f.torque_max *= k3;
    f.body_depth *= k;
    f.body_width *= k;
    f.mouth_offset *= k;
    SuctionParams& s = p.suction;
    s.gape_rest *= k;
    s.gape_max *= k;
    s.cavity_length *= k;
    s.cavity_radius *= k;
    s.protrusion_max *= k;
    if (s.mouth_width) *s.mouth_width *= k;
    s.U_max *= std::pow(k, base.size.flow_exponent);
    s.t_peak_gape *= std::pow(k, base.size.gape_time_exponent);
    p.throat.slit_height *= k;
    p.throat.slit_width *= k;
    p.wake.vent_volume *= k3;
    return p;
}

CoreParams load_params_json(const std::string& text, const CoreParams& base) {
    Json root = Parser(text).parse();
    if (root.kind != Json::Object) throw std::runtime_error("パラメータファイルの最上位はマッピングである必要があります");
    CoreParams p = base;
    std::set<std::string> names;
    visit_groups(p, [&](const char* name, auto& group) {
        names.insert(name);
        if (const Json* g = root.get(name)) build(group, *g, name);
    });
    check_known(root, names, "<root>");
    if (p.line.main_line_model != "sinking") bad("line.main_line_model", "C++ 版は sinking だけに対応しています");
    return p;
}

}  // namespace theawase
