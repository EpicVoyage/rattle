#include <stdio.h>
#include <stdlib.h>
#include <pthread.h>
static _Thread_local long tl = 5;
static _Thread_local long tz;
const char *msgs[] = {"zero", "one", "two"};
int counter = 3;
static void *run(void *p) { tz += (long)p; tl += tz; printf("thread %ld %ld\n", tl, tz); return 0; }
int main(int argc, char **argv) {
  pthread_t t; pthread_create(&t, 0, run, (void*)7); pthread_join(t, 0);
  tl++; printf("hello %s %d %ld %ld %s\n", msgs[argc], counter, tl, tz, getenv("HOME") ? "home" : "-");
  return 42;
}
