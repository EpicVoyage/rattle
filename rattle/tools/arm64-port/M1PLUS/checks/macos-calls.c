#include <stdio.h>
#include <errno.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
int main(void) {
    errno = 0; long w = writev(1, NULL, 0); printf("writev(1, 0 bufs) = %ld errno %d (%s)\n", w, errno, strerror(errno));
    int s = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(7001), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    bind(s, (void *)&a, sizeof a);
    struct msghdr m = {0};
    errno = 0; long r = recvmsg(s, &m, MSG_DONTWAIT); printf("recvmsg(0 iov, DONTWAIT) = %ld errno %d (%s)\n", r, errno, strerror(errno));
    /* multicast: member on 0.0.0.0 joins 239.1.2.3 on 127.0.0.1, sender bound to 127.0.0.1 */
    int mem = socket(AF_INET, SOCK_DGRAM, 0), snd = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in any = {.sin_family = AF_INET, .sin_port = 0, .sin_addr.s_addr = INADDR_ANY};
    bind(mem, (void *)&any, sizeof any); socklen_t l = sizeof any; getsockname(mem, (void *)&any, &l);
    struct sockaddr_in lo = {.sin_family = AF_INET, .sin_port = 0, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    bind(snd, (void *)&lo, sizeof lo);
    struct sockaddr_in g = {.sin_family = AF_INET, .sin_port = any.sin_port}; inet_pton(AF_INET, "239.1.2.3", &g.sin_addr);
    errno = 0; long s1 = sendto(snd, "\1", 1, 0, (void *)&g, sizeof g); printf("sendto group before join = %ld errno %d (%s)\n", s1, errno, strerror(errno));
    struct ip_mreq q; q.imr_multiaddr = g.sin_addr; q.imr_interface.s_addr = htonl(INADDR_LOOPBACK);
    errno = 0; int j = setsockopt(mem, IPPROTO_IP, IP_ADD_MEMBERSHIP, &q, sizeof q); printf("join = %d errno %d (%s)\n", j, errno, strerror(errno));
    errno = 0; long s2 = sendto(snd, "\2", 1, 0, (void *)&g, sizeof g); printf("sendto group after join = %ld errno %d (%s)\n", s2, errno, strerror(errno));
    struct timeval tv = {2, 0}; setsockopt(mem, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    char b[4]; errno = 0; long rr = recv(mem, b, 1, 0); printf("recv = %ld errno %d (%s) byte %d\n", rr, errno, strerror(errno), rr > 0 ? b[0] : -1);
    return 0;
}
