/* Swift から使う C の窓口。水中の様子（魚・エサ）は、結果が決まるまで渡さない。 */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct TAGame TAGame;

typedef enum { TA_ARMING = 0, TA_FISHING = 1, TA_AWASE = 2, TA_RESULT = 3 } TAPhase;
typedef enum { TA_HINT_NONE = 0, TA_HINT_HOLD_STILL = 1, TA_HINT_LOWER_HAND = 2 } TAHint;
/* ta_update の戻り値（ビットの和）。SLIP から先は手に返す手応えで、合わせた後に、物理でそれが起きた時に 1 度だけ立つ。
   アタリは知らせない（正解の合図になる）。空振りには手応えがない */
enum {
    TA_EVENT_ARMED = 1,
    TA_EVENT_STRIKE = 2,
    TA_EVENT_RESULT = 4,
    TA_EVENT_CATCH = 8,  /* 口掛かり */
    TA_EVENT_SLIP = 16,  /* すっぽ抜け・浅掛かり */
    TA_EVENT_SNAP = 32,  /* 糸切れ */
    TA_EVENT_HEAVY = 64, /* スレ・向こう合わせ */
};

typedef struct {
    double t;
    double top_x, top_y, bottom_x, bottom_y; /* ウキの両端 [m]。釣り人から見て x は右、y は水面から上向き */
    double marks;                            /* 水面に出ている目盛り */
    double rod_lift, rod_yaw;                /* 竿を構えから立てた量・左右の振り [rad] */
    TAPhase phase;
    TAHint hint;
    bool bait_gone; /* 両方のハリからエサが落ちた */
    bool landed; /* 口掛かりの後（物理は止まっている） */
    int hits, strikes;
    double fish_length, fish_mass; /* 釣れた魚 [m], [kg]。landed のときだけ */
} TAView;

typedef struct { double length, r_bottom, r_top; bool is_top; } TASegment;

typedef struct {
    double value, low, high, step;
} TASetting;

/* 設定の JSON を読んで始める。失敗したら NULL を返し、error に理由（日本語）を入れる。
   上書き用の JSON（*_override）は NULL でよい。書いた項目だけが変わる */
TAGame *ta_create(const char *physics, const char *physics_override, const char *game, const char *game_override, int64_t seed,
                  char *error, size_t error_size);
void ta_destroy(TAGame *g);

/* 入力。どちらか最後に選んだ方が竿になる */
void ta_use_motion(TAGame *g, bool on);
/* 画面の右・上・手前の単位ベクトル（鉛直を z とする地面の座標） */
void ta_attitude(TAGame *g, const double right[3], const double up[3], const double toward[3]);
void ta_touch(TAGame *g, bool touching, double x, double y);
void ta_rearm(TAGame *g);

int ta_update(TAGame *g, double frame_dt);
void ta_recast(TAGame *g);
TAView ta_view(const TAGame *g);
int ta_segments(const TAGame *g, TASegment *out, int capacity);
double ta_mark_spacing(const TAGame *g);

/* 結果。決まる前は空文字列。次の ta_update / ta_recast まで有効 */
const char *ta_result_kind(const TAGame *g);
const char *ta_result_title(const TAGame *g);
const char *ta_result_subtitle(const TAGame *g);
const char *ta_result_details(const TAGame *g); /* 改行区切り */
double ta_result_yaw(const TAGame *g);
/* 振り返り（Replay.swift と同じ形式）の長さを返し、out に書く。決まる前は 0 */
size_t ta_replay(const TAGame *g, uint8_t *out, size_t capacity);

typedef enum { TA_ACTIVITY = 0, TA_INTAKE = 1, TA_HOLD = 2, TA_FISH_COUNT = 3 } TAKnob;
TASetting ta_setting(const TAGame *g, TAKnob knob);
double ta_set(TAGame *g, TAKnob knob, double value);

#ifdef __cplusplus
}
#endif
