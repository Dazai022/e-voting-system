/**
 * ballot.controller.ts  (UPDATED — integrated with VC-MFA)
 *
 * All vote-casting endpoints now require BOTH:
 *   1. JWT authentication (existing)
 *   2. X-VC-Auth-Token header (new — issued by Python VC-MFA service)
 *
 * Replace apps/api/src/modules/ballot/ballot.controller.ts with this file.
 */
import {
  Controller,
  Post,
  Get,
  Body,
  Param,
  UseGuards,
  Req,
} from '@nestjs/common';
import {
  ApiTags,
  ApiOperation,
  ApiResponse,
  ApiBearerAuth,
  ApiHeader,
} from '@nestjs/swagger';
import { AuthGuard } from '@nestjs/passport';
import { VcMfaGuard } from '../../shared/guards/vc-mfa.guard';
import { BallotService } from './ballot.service';
import {
  CommitVoteDto,
  RevealVoteDto,
  VoteCommitmentDto,
  VoteStatusDto,
} from './dto/ballot.dto';
import { ErrorResponseDto } from '../../shared/dto/error.dto';

@ApiTags('ballot')
@Controller('ballot')
export class BallotController {
  constructor(private readonly ballotService: BallotService) {}

  /**
   * Prepare a vote commitment hash.
   * Requires JWT only (voter is choosing their vote — not yet casting).
   */
  @Post('prepare')
  @UseGuards(AuthGuard('jwt'))
  @ApiBearerAuth()
  @ApiOperation({ summary: 'Prepare vote commitment' })
  @ApiResponse({ status: 200, type: VoteCommitmentDto })
  @ApiResponse({ status: 401, type: ErrorResponseDto })
  async prepareVoteCommitment(
    @Body() commitVoteDto: CommitVoteDto,
  ): Promise<VoteCommitmentDto> {
    return this.ballotService.prepareVoteCommitment(commitVoteDto);
  }

  /**
   * Commit a vote — REQUIRES both JWT + VC-MFA token.
   * The VC-MFA token proves the voter completed visual cryptography auth.
   */
  @Post('commit')
  @UseGuards(AuthGuard('jwt'), VcMfaGuard)
  @ApiBearerAuth()
  @ApiHeader({
    name: 'X-VC-Auth-Token',
    description: 'VC-MFA authentication token from the visual cryptography service',
    required: true,
  })
  @ApiOperation({
    summary: 'Commit a vote (requires VC-MFA)',
    description:
      'Submits a vote commitment to the blockchain. ' +
      'Requires both JWT authentication AND successful visual cryptography MFA. ' +
      'The X-VC-Auth-Token header must be obtained from POST /auth/vc-authenticate.',
  })
  @ApiResponse({ status: 200, description: 'Vote committed successfully' })
  @ApiResponse({ status: 401, description: 'JWT or VC-MFA auth failed', type: ErrorResponseDto })
  @ApiResponse({ status: 400, description: 'Election not in commit phase', type: ErrorResponseDto })
  async commitVote(
    @Body() commitVoteDto: CommitVoteDto,
    @Req() req: any,
  ): Promise<void> {
    const userId = req.user.sub;
    // req.vcVoter is populated by VcMfaGuard
    const vcUsername = req.vcVoter?.username;

    await this.ballotService.markVoteCommitted(commitVoteDto.electionId, userId);
  }

  /**
   * Reveal a vote — REQUIRES both JWT + VC-MFA token.
   */
  @Post('reveal')
  @UseGuards(AuthGuard('jwt'), VcMfaGuard)
  @ApiBearerAuth()
  @ApiHeader({
    name: 'X-VC-Auth-Token',
    description: 'VC-MFA authentication token from the visual cryptography service',
    required: true,
  })
  @ApiOperation({
    summary: 'Reveal a vote (requires VC-MFA)',
    description: 'Reveals a previously committed vote. Requires VC-MFA re-authentication.',
  })
  @ApiResponse({ status: 200, description: 'Vote revealed successfully' })
  @ApiResponse({ status: 401, description: 'JWT or VC-MFA auth failed', type: ErrorResponseDto })
  async revealVote(
    @Body() revealVoteDto: RevealVoteDto,
    @Req() req: any,
  ): Promise<boolean> {
    const userId = req.user.sub;
    const isValid = await this.ballotService.validateVoteReveal(revealVoteDto, userId);
    if (isValid) {
      await this.ballotService.markVoteRevealed(revealVoteDto.electionId, userId);
    }
    return isValid;
  }

  /**
   * Get vote status for the authenticated voter in an election.
   * JWT only — no VC needed for read operations.
   */
  @Get('status/:electionId')
  @UseGuards(AuthGuard('jwt'))
  @ApiBearerAuth()
  @ApiOperation({ summary: 'Get vote status for current voter' })
  @ApiResponse({ status: 200, type: VoteStatusDto })
  async getVoteStatus(
    @Param('electionId') electionId: string,
    @Req() req: any,
  ): Promise<VoteStatusDto> {
    return this.ballotService.getVoteStatus(electionId, req.user.sub);
  }
}
